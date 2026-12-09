/* playground 채팅 보기 (docs/36f). `?view=playground`.
 * 게임·애드온 없이 질문 한 줄을 서비스로 보내 답을 받는 일반 챗 화면이다. 캐릭터 값(컨텍스트)은 보내지 않는다.
 * 상단의 "사용자 정보"에서 적재된 프로필(애드온 질의로 쌓인 저장 상태)을 고르면 그 id 만 보내고, 서비스가 애드온 질의와 같은 경로로 상태를 싣는다.
 * app.js 가 만든 등록부(window.WaskDash)에 자신을 등록한다. app.js 의 함수는 쓰지 않고, 도움 함수는 이 파일 안에 작게 둔다.
 * 모델·도구·서비스에서 온 문자열은 모두 textContent/텍스트 노드로만 넣는다(HTML 문자열 삽입 API, 인라인 스타일 속성 없음. CSP style-src 'self').
 * 쓰기 요청은 WaskDash.writeFetch(P5a 토큰)로만 보낸다. 서버 이벤트 연결을 따로 열지 않고 WaskDash.onSse 로 받는다.
 * 화면 판단(요청 본문, 키 동작, 경로 선택, 오류 문구, 로컬 데이터 표시, 질문 상태)은 `@pure-start` 구간에 모아 node 로 시험한다.
 */
'use strict';

(() => {
  if (!window.WaskDash) return;

  // @pure-start pgbase  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다)
  const str = (v) => (v === null || v === undefined ? '' : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
  const QID_RE = /^PL0[2-9ACDEFGHJKMNPQRTWXY]{3}-\d{3,}$/;      // 서비스 입구가 내는 질의 ID(애드온 알파벳에 없는 0 으로 시작)
  const isPgQid = (q) => typeof q === 'string' && QID_RE.test(q);
  const TOOL = { wowlocal: '로컬 DB', wowdb: '웹 DB', wowwiki: '위키', wowfstate: '내 정보', wowgame: '게임 조회', WebSearch: '웹 검색', WebFetch: '웹 문서 읽기' };
  const toolLabel = (t) => {
    const k = str(t).replace(/^mcp__([a-z]+)__.*$/, '$1').replace(/^([a-z]+)\..*$/, '$1');
    return TOOL[k] || str(t) || '-';
  };
  const FINAL = ['done', 'error'];
  const isFinal = (s) => FINAL.indexOf(s) >= 0;
  const fmtMs = (n) => (num(n) === null ? '-' : n >= 1000 ? `${(n / 1000).toFixed(1)}초` : `${Math.round(n)}ms`);
  const STAGE_NAME = { queued: '접수', research: '조사 중', compose: '답변 작성 중', done: '완료', error: '오류' };
  const stageName = (n) => STAGE_NAME[n] || str(n);
  const PROFILE_RE = /^[0-9a-f]{8}$/;                                 // 적재된 프로필 id(서비스의 PID_RE 와 같은 모양)
  const EXAMPLES = ['오그리마 경매장은 어디에 있나요?', '불모의 땅에서 레벨 15쯤 갈 만한 퀘스트가 있나요?', '전사는 몇 레벨에 방어 태세를 배우나요?'];
  // @pure-end pgbase

  // @pure-start pgreq  (요청 본문과 키 동작)
  // 질문 본문 외의 값(캐릭터, 지역, 레벨 등)은 보내지 않는다. 기본 경로는 options 에 route·model 키를 넣지 않는다.
  // 사용자 정보는 서버가 profile.available 을 준 경우에만, 고른 프로필 id(소문자 16진 8자리) 하나만 보낸다.
  // 경로를 지정하면 route 를 보낸다. 개발 모드(o.devMode === true)일 때만 model(모델 id 또는 null)과 추론 깊이(effort, 그 경로가 깊이를 고를 수 있을 때만)를 더한다.
  // 개발 모드가 꺼져 있으면 화면에 남은 모델·깊이 선택은 무시하고 보내지 않는다(서비스가 그 경로에 기억한 값으로 돈다). local_data 는 서버가 toggle 을 켜 준 경우에만 보낸다.
  function askOptions(o) {
    const out = {};
    if (typeof o.route === 'string' && o.route !== '') {
      out.route = o.route;
      if (o.devMode === true) {
        out.model = typeof o.model === 'string' && o.model !== '' ? o.model : null;
        if (typeof o.effort === 'string' && o.effort !== '') out.effort = o.effort;
      }
    }
    if (o.localToggle === true) out.local_data = o.localOn !== false;
    if (o.profileOk === true && typeof o.profile === 'string' && PROFILE_RE.test(o.profile)) out.profile = o.profile;
    return out;
  }
  function askBody(o) {
    const body = { intent: 'ask', text: str(o.text).trim(), options: askOptions(o) };
    if (o.session) body.session = o.session;
    return body;
  }
  // 입력창의 키 한 번이 하는 일: 'send'(보내기), 'stop'(중지), 'none'(막기만 함), 'pass'(브라우저 기본 동작: 글자, 줄바꿈).
  // Enter 는 한글 조합 중이면 보내지 않는다(isComposing, keyCode 229). Shift+Enter 는 줄바꿈이다.
  function keyAction(k) {
    if (k.key === 'Escape') return k.active ? 'stop' : 'pass';
    if (k.key !== 'Enter') return 'pass';
    if (k.isComposing || k.keyCode === 229 || k.shiftKey) return 'pass';
    return k.active || !k.canSend ? 'none' : 'send';
  }
  // @pure-end pgreq

  // @pure-start pgroute  (경로·모델 선택: GET /api/providers 의 행을 그대로 따르고, capabilities.connect 가 있으면 준비 상태를 덧붙인다)
  const STATE_TEXT = {
    not_installed: '설치 안 됨', version_unsupported: '지원하지 않는 버전', logged_out: '로그아웃', logging_in: '로그인 진행 중',
    logged_in: '로그인됨', expiring: '곧 만료', expired: '만료됨', rate_limited: '사용 한도에 도달함', policy_blocked: '사용할 수 없음',
    unavailable: '이 빌드에서는 쓸 수 없음', unknown: '확인 안 됨',
  };
  const REFUSE_TEXT = { adapter_missing: '이 빌드에는 연결 어댑터가 없음', not_eligible: '활성 경로로 고를 수 없음', policy_blocked: '사용할 수 없음' };
  const LIMIT_WARN = '이 경로는 사용 한도에 도달했습니다. 보내도 한도 안내만 받습니다.';     // 보내기는 막지 않는다(사용자 결정)
  const BAD_STATES = ['not_installed', 'version_unsupported', 'logged_out', 'expired', 'policy_blocked', 'rate_limited', 'unavailable'];
  const SETUP_REASON = {
    no_selection: '사용할 모델 경로를 고르지 않았습니다.', notice_required: '고른 경로의 전송 안내를 확인하지 않았습니다.',
    not_installed: '고른 경로의 CLI 가 설치돼 있지 않습니다.', version_unsupported: '고른 경로의 CLI 버전이 지원 범위 밖입니다.',
    policy_blocked: '고른 경로를 지금 쓸 수 없습니다.', logged_out: '고른 경로에 로그인하지 않았습니다.', expired: '고른 경로의 로그인이 만료됐습니다.',
    unknown: '모델 경로의 상태를 확인하지 못했습니다.', not_eligible: '고른 경로는 아직 활성 경로로 쓸 수 없습니다.',
    unavailable: '고른 경로를 이 빌드에서는 쓸 수 없습니다.', adapter_missing: '고른 경로를 이 빌드에서는 쓸 수 없습니다.', model_unresolved: '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.',
    auth_required: '고른 경로에 로그인하지 않았습니다.', cli_missing: '고른 경로의 CLI 를 찾지 못했습니다.', cli_version_unsupported: '고른 경로의 CLI 버전이 지원 범위 밖입니다.',
  };
  const stateText = (st) => STATE_TEXT[st && st.state] || `확인하지 못한 상태(${str(st && st.state) || '없음'})`;
  const reasonText = (code) => SETUP_REASON[code] || (code ? `준비되지 않았습니다(${str(code)}).` : '준비되지 않았습니다.');
  // 경로 행 하나의 사유: 상태, 연결 준비, 선택 거부, 고를 수 없음 순. 고를 수 있는 행에도 상태는 늘 붙는다
  function routeReason(r, cr) {
    const parts = [stateText(r.status)];
    if (cr && cr.ready === false) parts.push(`준비 안 됨: ${reasonText(cr.reason)}`);
    else if (cr && cr.ready === true) parts.push('준비됨');
    const g = r.gate || {};
    if (g.passed === false) parts.push(REFUSE_TEXT[g.reason] || (g.reason ? `선택 거부: ${str(g.reason)}` : '선택 거부'));
    if (r.selectable !== true) parts.push('고를 수 없음');
    return parts.join(' · ');
  }
  // 고를 수 있지만 보내면 서버가 거부할 수 있는 상태
  const routeWarn = (r, cr) => (r.selectable === true && r.status && r.status.state === 'rate_limited' ? LIMIT_WARN
    : r.selectable === true && (BAD_STATES.indexOf(r.status && r.status.state) >= 0 || (cr && cr.ready === false))
      ? '이 경로는 지금 상태에서 질문을 거부할 수 있습니다.' : '');
  // 단계가 가리키는 모델 이름(모델 없이 돌면 서버가 준 이름, 없으면 제공자 기본. 모델이 필수인 경로가 풀지 못했으면 확인 전)
  // 그 단계에서 실행 인자로 걸리는 깊이(x.effort)가 있으면 깊이 이름을 덧붙인다(예: 'GPT-6-Luna · 낮음').
  function resolvedText(x, efforts) {
    if (!x || typeof x !== 'object') return '';
    if (x.source === 'unresolved') return '확인 전';
    if (x.source === 'default' || x.source === 'fallback' || !x.model) return str(x.label) || '제공자 기본';
    const name = str(x.label) || str(x.model);
    const e = str(x.effort) ? arr(efforts).find((y) => y && y.id === x.effort) : null;
    return e ? `${name} · ${str(e.label) || x.effort}` : name;
  }
  // 깊이 선택지: 서버가 준 efforts(그 경로가 지원하는 깊이만). 해석 상태가 fallback 이면 걸지 못해 기본으로 실행된다는 뜻이다.
  function effortList(efforts) {
    return arr(efforts).filter((e) => e && typeof e.id === 'string').map((e) => ({
      id: e.id, label: str(e.label) || e.id, def: !!e.default, res: e.resolved && e.resolved.source === 'fallback' && !e.default ? '적용 안 됨' : '',
    }));
  }
  function modelList(models, efforts) {
    return arr(models).map((m) => ({ id: m && typeof m.id === 'string' ? m.id : null, label: str(m && m.label) || str(m && m.id) || '기본', def: !!(m && m.default), res: resolvedText(m && m.resolved, efforts) }));
  }
  // 고를 수 있는지는 서버가 준 selectable 하나만 본다(어댑터 있음, 차단 밖, 연동 상태: 대시보드 경로 라디오와 같은 규칙).
  // providers 가 없으면(404 등) capabilities.connect.routes 의 ready 로 대신한다.
  function routeChoices(prov, connect) {
    const crs = {};
    for (const c of arr(connect && connect.routes)) if (c && typeof c.id === 'string') crs[c.id] = c;
    const rows = arr(prov && prov.routes).filter((r) => r && typeof r.id === 'string');
    if (rows.length) {
      return rows.map((r) => ({
        id: r.id, label: str(r.label) || r.id, enabled: r.selectable === true, reason: routeReason(r, crs[r.id]), warn: routeWarn(r, crs[r.id]), models: modelList(r.models, r.efforts), efforts: effortList(r.efforts),
        model: typeof r.model === 'string' ? r.model : null, effort: typeof r.effort === 'string' ? r.effort : null,   // 서비스가 그 경로에 기억한 단계·깊이(개발 모드가 꺼진 화면이 읽기 전용으로 보인다)
        web: crs[r.id] && typeof crs[r.id].web === 'boolean' ? crs[r.id].web : null,
      }));
    }
    return Object.values(crs).map((c) => ({
      id: c.id, label: str(c.label) || c.id, enabled: c.ready === true, reason: c.ready === true ? '준비됨' : `준비 안 됨: ${reasonText(c.reason)}`, warn: '', models: [], efforts: [],
      web: typeof c.web === 'boolean' ? c.web : null,
    }));
  }
  function defaultModel(choice) {
    const d = choice.models.find((m) => m.def) || choice.models[0];
    return d ? d.id : null;
  }
  // 저장된 선택이 지금 목록에서 고를 수 있는 경로인지 확인한다. 아니면 기본 경로(빈 값)로 돌아간다.
  function defaultEffort(choice) {
    const d = choice.efforts.find((e) => e.def) || choice.efforts[0];
    return d ? d.id : null;
  }
  function routeSelection(choices, route, model, effort) {
    if (!route) return { route: '', model: null, effort: null };
    const c = choices.find((x) => x.id === route);
    if (!c || !c.enabled) return { route: '', model: null, effort: null };
    const ok = c.models.some((m) => m.id === model);
    const eok = c.efforts.some((e) => e.id === effort);
    return { route: c.id, model: ok ? model : defaultModel(c), effort: eok ? effort : defaultEffort(c) };
  }
  const DEFAULT_ROUTE_LABEL = '기본 경로(설정에서 고른 경로)';
  // 기본 경로가 지금 가리키는 곳(설정에서 고른 경로와 모델)
  // 지금 적용되는 모델·깊이 문구(예: '예시 모델 (light) · 낮음'): 단계가 가리키는 모델(서버가 푼 이름, 없으면 단계 이름)에 기본이 아닌 깊이 이름을 덧붙인다.
  function appliedText(models, efforts, modelId, effortId) {
    const m = arr(models).find((x) => x && x.id === modelId) || arr(models).find((x) => x && x.def) || arr(models)[0];
    let txt = m ? (str(m.res) || str(m.label)) : '';
    const e = arr(efforts).length > 1 ? arr(efforts).find((x) => x && x.id === effortId) : null;
    if (e && !e.def && str(e.label) && !txt.includes(str(e.label))) txt = txt ? `${txt} · ${str(e.label)}` : str(e.label);
    return txt;
  }
  // dev === false(개발 모드 꺼짐)이면 고른 단계 이름 대신 지금 적용되는 모델·깊이를 보인다.
  function defaultRouteDetail(prov, dev) {
    const sel = prov && prov.selection;
    if (!sel || !sel.route) return '설정에서 고른 경로가 없습니다';
    const r = arr(prov.routes).find((x) => x && x.id === sel.route);
    const m = r ? arr(r.models).find((x) => x && x.id === sel.model) : null;
    if (dev === false && r) {
      const txt = appliedText(modelList(r.models, r.efforts), effortList(r.efforts), sel.model, typeof sel.effort === 'string' ? sel.effort : r.effort);
      return `${str(r.label)}${txt ? ` · ${txt}` : ''}`;
    }
    return `${r ? str(r.label) : sel.route}${m ? ` · ${str(m.label)}` : ''}`;
  }
  // 경로·모델 선택 아래의 한 줄(고른 곳)
  function routeNote(choices, route, model, prov, effort, dev) {
    if (!route) return prov ? `기본 경로로 보냅니다: ${defaultRouteDetail(prov, dev)}.` : '기본 경로로 보냅니다.';
    const c = choices.find((x) => x.id === route);
    if (dev === false) {   // 개발 모드 꺼짐: 질문마다 모델·깊이를 지정하지 않는다. 그 경로가 지금 쓰는 값만 알린다
      const txt = c ? appliedText(c.models, c.efforts, c.model, c.effort) : '';
      return `이 질문은 ${c ? c.label : route}${txt ? ` · ${txt}` : ''} 경로로 보냅니다.`;
    }
    const m = c ? c.models.find((x) => x.id === model) : null;
    const e = c && effort ? c.efforts.find((x) => x.id === effort) : null;
    return `이 질문은 ${c ? c.label : route}${m ? ` · ${m.label}` : ''}${e && !e.def ? ` · 추론 ${e.label}` : ''} 경로로 보냅니다.`;
  }
  // 질문이 가는 경로(지정한 경로, 없으면 설정에서 고른 기본 경로)가 웹 검색을 못 쓰면 참. 서버가 알려 주지 않았으면(null) 거짓
  const WEB_OFF_NOTE = '이 경로는 웹 검색을 쓸 수 없습니다.';
  function routeWebOff(choices, route, prov) {
    const id = route || (prov && prov.selection && typeof prov.selection.route === 'string' ? prov.selection.route : '');
    const c = id ? choices.find((x) => x.id === id) : null;
    return !!c && c.web === false;
  }
  // 기본 경로가 준비됐는지: connect 가 있으면 그것을, 없으면 providers 의 ready 를 본다. 모르면 ready 는 null(막지 않는다).
  function defaultReady(prov, connect) {
    if (connect && typeof connect.ready === 'boolean') return { ready: connect.ready, reason: connect.setup && connect.setup.reason };
    if (prov && typeof prov.ready === 'boolean') return { ready: prov.ready, reason: prov.setup && prov.setup.reason };
    return { ready: null, reason: null };
  }
  const setupText = (reason) => `${SETUP_REASON[reason] || '모델 경로가 준비되지 않았습니다.'} 모델 선택에서 경로를 준비한 뒤 보내세요.`;
  // @pure-end pgroute

  // @pure-start pglocal  (로컬 데이터 한 줄: capabilities.local_data 가 있으면 그것을, 없으면 tools 의 wowlocal 을 읽는다)
  function localDataState(caps) {
    if (!caps || typeof caps !== 'object') return { known: false, present: false, reason: '', toggle: false };
    const ld = caps.local_data && typeof caps.local_data === 'object' ? caps.local_data : null;
    if (ld && typeof ld.present === 'boolean') return { known: true, present: ld.present, reason: str(ld.reason), toggle: ld.toggle === true };
    const t = arr(caps.tools).find((x) => x && x.name === 'wowlocal');
    if (!t) return { known: false, present: false, reason: '', toggle: false };
    return { known: true, present: !!t.active, reason: str(t.reason), toggle: false };
  }
  function localDataText(st, on) {
    if (!st.known) return '로컬 데이터: 확인하지 못함';
    if (!st.present) return `로컬 데이터: 없음${st.reason ? `(${st.reason})` : ''}`;
    if (st.toggle && on === false) return '로컬 데이터: 사용 안 함';
    return '로컬 데이터: 포함됨';
  }
  // @pure-end pglocal

  // @pure-start pgprof  (사용자 정보 선택: GET /api/profiles 의 행과 capabilities.profile 을 읽는다. 프로필에는 캐릭터 이름이 없다)
  const profileAvailable = (caps) => !!(caps && caps.profile && typeof caps.profile === 'object' && caps.profile.available === true);
  function agoText(sec) {
    if (num(sec) === null || sec < 0) return '시각 모름';
    if (sec < 60) return '방금';
    if (sec < 3600) return `${Math.floor(sec / 60)}분 전`;
    if (sec < 86400) return `${Math.floor(sec / 3600)}시간 전`;
    return `${Math.floor(sec / 86400)}일 전`;
  }
  // 목록 항목: id 앞 6자리, 저장된 정보 종류 수, 마지막 갱신(지금 기준)
  function profileChoices(rows, nowSec) {
    return arr(rows).filter((r) => r && typeof r.pid === 'string' && PROFILE_RE.test(r.pid)).map((r) => ({
      id: r.pid, label: `프로필 ${r.pid.slice(0, 6)} · 정보 ${num(r.cats) === null ? '?' : r.cats}종 · 갱신 ${num(r.updated) === null ? '시각 모름' : agoText(nowSec - r.updated)}`,
    }));
  }
  // 고른 프로필이 지금 목록에 있고 서비스가 받을 때만 유지한다. 아니면 '없음'(빈 값)
  const profileSelection = (choices, pid, available) => (available && choices.some((c) => c.id === pid) ? pid : '');
  const PROVIDER_OF = { claude: 'Anthropic', codex: 'OpenAI', gemini: 'Google' };
  // 질문이 가는 경로(지정한 경로, 없으면 설정에서 고른 기본 경로)의 제공자. 모르면 셋을 모두 적는다(docs/privacy.md 의 경로별 목적지)
  function providerName(route, prov) {
    const id = route || (prov && prov.selection && typeof prov.selection.route === 'string' ? prov.selection.route : '');
    return PROVIDER_OF[str(id).split('.')[0]] || 'Anthropic, OpenAI, Google';
  }
  function profileNote(pid, route, prov) {
    if (!pid) return '';
    return `사용자 정보: 프로필 ${pid.slice(0, 6)}의 저장 상태(목차와 모델이 도구로 읽는 항목)를 질문에 싣습니다. 이 정보가 고른 경로의 제공자(${providerName(route, prov)})로 전달됩니다.`;
  }
  // @pure-end pgprof

  // @pure-start pgerr  (오류 문구. 요청 응답의 오류와 질의 기록의 err 는 서로 다른 표다)
  const FIELD_NAME = { body: '요청 본문', text: '질문', intent: '질문 유형', session: '대화', options: '옵션', 'options.route': '경로', 'options.model': '모델', 'options.local_data': '로컬 데이터', 'options.profile': '사용자 정보' };
  const fieldName = (f) => FIELD_NAME[str(f)] || str(f) || '알 수 없는 항목';
  // 경로를 지정한 질문이 서버에서 거부될 때(409)의 코드별 문구. link 는 문구 옆에 붙일 이동 링크의 종류다.
  const ROUTE_ERR = {
    adapter_missing: ['이 빌드에는 고른 경로의 연결 어댑터가 없습니다. 다른 경로를 고르세요.', 'providers'],
    model_unresolved: ['고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.', 'providers'],
    policy_blocked: ['고른 경로를 지금 사용할 수 없습니다. 모델 선택에서 상태를 확인하세요.', 'providers'],
    notice_required: ['고른 경로의 전송 안내를 아직 확인하지 않았습니다. 전송 안내를 확인한 뒤 다시 보내세요.', 'notice'],
    cli_missing: ['고른 경로의 CLI 를 찾지 못했습니다. 모델 선택에서 설치 안내를 확인하세요.', 'providers'],
    cli_version_unsupported: ['고른 경로의 CLI 버전이 지원 범위 밖입니다. 모델 선택에서 상태를 확인하세요.', 'providers'],
    auth_required: ['고른 경로에 로그인하지 않았습니다. 모델 선택에서 로그인한 뒤 다시 보내세요.', 'providers'],
    invalid: ['고른 경로나 모델이 맞지 않습니다. 목록에서 다시 고르세요.', ''],
    route_unsupported: ['이 서비스는 경로를 지정한 질문을 받지 못합니다. 기본 경로로 보내세요.', ''],
  };
  // 질문 보내기(POST /api/playground/ask)가 거부될 때의 문구. 돌려주는 값: { text, link } (link 는 '', 'providers', 'notice')
  function askError(status, body, retryAfter) {
    const code = body && typeof body.error === 'string' ? body.error : '';
    const field = body && typeof body.field === 'string' ? body.field : '';
    const msg = body && typeof body.message === 'string' ? body.message : '';
    const out = (text, link) => ({ text, link: link || '' });
    if (status === 400 && code === 'bad_query') {
      if (field === 'options.route' || field === 'options.model') return out('이 서비스는 질문마다 경로를 지정받지 못합니다. 경로를 기본 경로로 두고 보내세요.');
      if (field === 'options.local_data') return out('이 서비스는 로컬 데이터 선택을 받지 못합니다. 서비스를 새 버전으로 바꾸세요.');
      if (field === 'options.profile') return out('사용자 정보 선택을 서비스가 받지 못했습니다. 사용자 정보를 다시 고르거나 없음으로 두고 보내세요.');
      return out(`질문 형식이 올바르지 않습니다: ${fieldName(field)}`);
    }
    if (status === 409 && code === 'setup_required') {
      const r = body && typeof body.reason === 'string' ? body.reason : '';
      return out(setupText(r), 'providers');
    }
    if (ROUTE_ERR[code] && (status === 409 || status === 400)) return out(ROUTE_ERR[code][0], ROUTE_ERR[code][1]);
    if (status === 400 && code === 'profile_not_found') return out('고른 사용자 정보를 찾지 못했습니다. 목록을 새로 읽었으니 다시 고르세요.');
    if (status === 409 && code === 'profile_unavailable') return out('이 서비스에는 사용자 정보 저장소가 없습니다. 사용자 정보를 없음으로 두고 보내세요.');
    if (status === 409 && code === 'paused') return out('질문 처리가 멈춰 있습니다. 트레이에서 다시 시작한 뒤 보내세요.');
    if (status === 409 && code === 'busy') return out('앞 질문이 아직 끝나지 않았습니다. 끝난 뒤 다시 보내세요.');
    if (status === 409 && code === 'queue_full') return out('대기 중인 질문이 많습니다. 잠시 뒤 다시 보내세요.');
    if (status === 429) {
      const n = Math.ceil(Number(retryAfter));
      return out(`요청이 너무 잦습니다. ${n > 0 && isFinite(n) ? `${n}초 뒤` : '잠시 뒤'} 다시 보내세요.`);
    }
    if (status === 413) return out('질문이 너무 깁니다. 질문을 줄여 다시 보내세요.');
    if (status === 415) return out('요청 형식을 서비스가 받지 못했습니다(415). 페이지를 새로 고치세요.');
    if (status === 403) return out(code === 'bad_token' ? '요청 토큰이 맞지 않습니다. 페이지를 새로 고치세요.' : '서비스가 요청을 거부했습니다(403). 페이지를 새로 고친 뒤 다시 보내세요.');
    if (status === 421) return out('서비스가 이 주소의 요청을 받지 않습니다(421). 대시보드를 서비스가 알려 준 주소로 여세요.');
    if (status === 404) return out('이 서비스에는 playground 가 없습니다. 서비스를 새 버전으로 바꾸세요.');
    if (status === 500) return out('질문을 접수하지 못했습니다. 서비스 로그를 확인하세요.');
    return out(msg || `보내지 못했습니다(${status || '연결 실패'}).`);
  }
  // 질의 기록의 err 코드. 정확히 일치를 먼저 보고, 없으면 부분 일치. 모르는 코드는 코드를 그대로 보인다.
  // bad_query 와 slots 는 대시보드 기본 문구가 게임·애드온 안내라서 playground 용으로 바꾼다.
  const REC_ERRORS = [
    ['auth_required', '로그인이 필요합니다. 모델 선택 화면에서 다시 로그인하세요.'],
    ['rate_limited', '사용 한도에 도달했습니다. 한도가 풀린 뒤 다시 질문하거나 모델 선택에서 다른 경로를 고르세요.'],
    ['overloaded', '제공자 서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요.'],
    ['entitlement_missing', '이 계정으로는 고른 모델을 쓸 수 없습니다. 모델 선택 화면에서 모델이나 경로를 바꾸세요.'],
    ['policy_blocked', '고른 경로를 지금 쓸 수 없습니다. 모델 선택 화면에서 경로를 확인하세요.'],
    ['cli_version_unsupported', '설치된 CLI 버전이 지원 범위 밖입니다. 모델 선택 화면에서 상태를 확인하세요.'],
    ['cli_missing', '고른 경로의 CLI 를 찾지 못했습니다. 모델 선택 화면에서 설치 안내를 확인하세요.'],
    ['cmdline_too_long', '질문이 너무 길어 CLI 명령줄 한도를 넘었습니다. 질문을 줄여 다시 시도하세요.'],
    ['adapter_missing', '이 빌드에는 고른 경로의 연결 어댑터가 없습니다. 모델 선택 화면에서 다른 경로를 고르세요.'],
    ['model_unresolved', '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.'],
    ['unsupported_capability', '고른 경로의 실행기가 아직 이 기능을 지원하지 않습니다.'],
    ['isolation_violation', '허용하지 않은 도구 사용이 감지되어 결과를 버렸습니다.'],
    ['transient_network', '네트워크 연결에 실패했습니다. 잠시 후 다시 질문하세요.'],
    ['login_timeout', '로그인 시간이 지나 중단됐습니다. 모델 선택 화면에서 다시 시도하세요.'],
    ['login_cancelled', '로그인을 취소했습니다.'],
    ['login_state_mismatch', '로그인 응답이 이 요청과 맞지 않아 버렸습니다. 다시 시도하세요.'],
    ['giveup', '중지했습니다. 조사를 시작하기 전에 멈춘 질문입니다.'],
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
    ['bad_query', '질문 형식이 올바르지 않아 처리하지 않았습니다. 질문 내용을 확인하세요.'],
  ];
  function recErrorText(err) {
    const e = str(err);
    if (!e) return '';
    const hit = REC_ERRORS.find(([k]) => k === e) || REC_ERRORS.find(([k]) => e.indexOf(k) >= 0);
    return hit ? hit[1] : `오류(${e})`;
  }
  // 오류 상세(디버깅용 짧은 코드): 질의 기록 timing.err_detail. `<종류>:<이름>` 한 줄이고 어댑터가 정리한 값이다(도구 이름·항목 형식뿐, 질문·인자 없음).
  // 종류가 tool 이면 허용하지 않은 도구 이름, item 이면 허용하지 않은 항목 형식 이름이다. 모양이 맞지 않는 값은 보이지 않는다.
  const DETAIL_RE = /^[a-z]{2,8}:[A-Za-z0-9._:?-]{1,64}$/;
  const DETAIL_KIND = { tool: '위반 도구', item: '위반 항목' };
  function errDetailText(detail) {
    const d = str(detail);
    if (!DETAIL_RE.test(d)) return '';
    const i = d.indexOf(':');
    const label = DETAIL_KIND[d.slice(0, i)];
    return label ? `${label}: ${d.slice(i + 1)}` : `오류 상세: ${d}`;
  }
  const CANCEL_TEXT = {
    skipped: '중지했습니다. 조사를 시작하기 전이라 비용이 들지 않았습니다.',
    suppressed: '중지했습니다. 이미 시작한 조사는 끝날 때까지 돌고 결과는 보이지 않습니다.',
    finished: '이미 끝난 질문이라 중지할 것이 없습니다.',
    unknown: '이 질문은 중지할 수 없습니다(서비스가 모르는 질문입니다).',
  };
  const cancelText = (result) => CANCEL_TEXT[result] || `중지 결과를 확인하지 못했습니다(${str(result) || '없음'}).`;
  // 중지가 받아들여져 화면에서 더는 기다리지 않는 결과
  const STOPPED = ['skipped', 'suppressed', 'unknown'];
  // @pure-end pgerr

  // @pure-start pgturn  (질문 한 건의 상태: SSE 이벤트를 받아 갱신한다)
  function newTurn(resp, question) {
    return {
      qid: str(resp.qid), session: str(resp.session), question: str(question), status: str(resp.status) || 'queued', stage: 'queued', tools: {},
      progress: null, facts: [], sum: null, detail: null, partLines: null, err: '', cancel: '', t0: Date.now() / 1000,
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
      case 'part':      // 빠른 답이 먼저 오고 자세한 답이 이어서 온다: 줄을 그때그때 채운다
        if (!Array.isArray(d.lines)) return false;
        turn.partLines = d.lines.map(str);
        if (!isFinal(turn.status) && d.final !== true) turn.status = 'part';
        return true;
      case 'answer':
        turn.detail = d;
        turn.status = str(d.status) || turn.status;
        if (d.err) turn.err = str(d.err);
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
  // 질의 상세의 오류 상세 한 줄(없으면 ''). 요청 번호(qid)와 대화 번호(session)는 서버가 낸 값 그대로 보인다(새로 만들지 않는다)
  const turnErrDetail = (t) => {
    const tm = turnRec(t).timing;
    return errDetailText(tm && typeof tm === 'object' ? tm.err_detail : '');
  };
  const COPY_TEXT = { copied: '복사됨', selected: '선택됨(Ctrl+C)' };
  const turnLines = (t) => {
    const rec = turnRec(t);
    return Array.isArray(rec.lines) && rec.lines.length ? rec.lines : arr(t.partLines);
  };
  const toolTotal = (rec) => Object.values(rec.tools && typeof rec.tools === 'object' ? rec.tools : {}).reduce((a, n) => a + (num(n) || 0), 0);
  // 도구를 하나도 쓰지 않은 완료 답(캐시 적중 제외). 답 옆에 작게 `신뢰 낮음` 만 남긴다
  function noToolAnswer(turn) {
    const rec = turnRec(turn);
    return turn.status === 'done' && !rec.cached && !!turn.detail && toolTotal(rec) === 0 && arr(rec.calls).length === 0;
  }
  // 중지가 받아들여졌으면 화면은 더는 기다리지 않는다(서버에서 끝까지 도는 조사의 결과는 보이지 않는다)
  const turnStopped = (t) => !!t && STOPPED.indexOf(t.cancel) >= 0;
  const turnActive = (t) => !!t && !isFinal(t.status) && !turnStopped(t);
  // 보내기를 막는 사유. 없으면 null. { text, link } 로 돌려주고 막는 순서가 곧 화면에 보이는 우선순위다.
  function sendBlock(s) {
    if (s.noService) return { text: '이 서비스에는 playground 가 없습니다. 서비스를 새 버전으로 바꾸세요.', link: '' };
    if (str(s.text).length > s.textMax) return { text: `질문은 ${s.textMax}자까지입니다.`, link: '' };
    if (s.route && s.routeBlocked) return { text: s.routeBlocked, link: 'providers' };
    if (!s.route && s.ready === false) return { text: setupText(s.reason), link: 'providers' };
    return null;
  }
  // @pure-end pgturn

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
  // 번호 복사: 클립보드에 쓰고, 안 되면 번호 글자를 선택해 두어 직접 복사하게 한다. 'copied' | 'selected'
  async function copyText(text, srcEl) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return 'copied'; }
    } catch (_) { /* 폴백으로 */ }
    try {
      const sel = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(srcEl);
      sel.removeAllRanges();
      sel.addRange(range);
      if (document.execCommand && document.execCommand('copy')) return 'copied';
    } catch (_) { /* 선택된 채로 둔다 */ }
    return 'selected';
  }
  // 번호 한 줄: 고정폭 번호(한 번 눌러 전체 선택) + 복사 버튼. 버튼 글자는 눌린 뒤 잠깐만 바뀐다(대화 열을 다시 그리지 않는다)
  function idChip(label, value, extra) {
    const code = h('code', { class: 'pg-idval', text: value, title: `${label}를 복사해 서비스 로그나 질의 기록에서 찾을 수 있습니다.` });
    const btn = h('button', { type: 'button', class: 'btn btn-ghost btn-sm pg-copy', 'aria-label': `${label} 복사` , text: '복사' });
    let timer = null;
    btn.addEventListener('click', async () => {
      const r = await copyText(value, code);
      btn.textContent = COPY_TEXT[r] || COPY_TEXT.selected;
      clearTimeout(timer);
      timer = setTimeout(() => { btn.textContent = '복사'; }, 1800);
    });
    return h('span', { class: 'pg-id' }, h('span', { class: 'pg-idlabel', text: label }), code, btn, extra || null);
  }
  const POLL_MS = 2500;          // SSE 가 늦거나 끊겨도 진행 중 질문의 기록을 읽는 간격
  const REFRESH_MS = 20000;      // 경로·로컬 데이터 상태를 다시 읽는 간격
  const CACHE_NOTE = '경로를 지정한 질문은 답 캐시를 읽거나 쓰지 않습니다.';
  const LINK_TEXT = { providers: '모델 선택', notice: '전송 안내' };

  async function jget(url) {
    const r = await fetch(url, { cache: 'no-store' });
    let data = null;
    try { data = await r.json(); } catch (_) { /* 본문이 JSON 이 아님 */ }
    return { ok: r.ok, status: r.status, data };
  }

  // ------------------------------------------------------------------ 상태
  const S = {
    els: {}, caps: null, capsStatus: 0, prov: null, provStatus: 0, choices: [],
    route: '', model: null, effort: null,  // 질문마다 고르는 경로(빈 값이 기본 경로)와 모델 단계·추론 깊이
    localOn: true,                         // 서버가 toggle 을 켜 준 경우에만 쓰는 스위치 값
    profiles: [], profile: '',             // 적재된 프로필 목록(GET /api/profiles)과 고른 프로필(빈 값이 없음)
    session: null, items: [], nextId: 1, sending: false, announced: new Map(), logSig: '',
  };
  const turns = () => S.items.filter((i) => i.kind === 'turn').map((i) => i.turn);
  const turnOf = (qid) => turns().find((t) => t.qid === qid) || null;
  const activeTurn = () => turns().find(turnActive) || null;
  const textMax = () => num(S.caps && S.caps.limits && S.caps.limits.text_max) || 200;
  const connectOf = () => (S.caps && S.caps.connect && typeof S.caps.connect === 'object' ? S.caps.connect : null);
  const localState = () => localDataState(S.caps);
  const addItem = (item) => { item.id = S.nextId++; S.items.push(item); return item; };

  // ------------------------------------------------------------------ 데이터 읽기
  async function loadCaps() {
    try {
      const r = await jget('/api/playground/capabilities');
      S.capsStatus = r.status;
      S.caps = r.ok ? r.data : null;
    } catch (_) { S.capsStatus = 0; S.caps = null; }
    rebuildChoices();
  }
  async function loadProviders() {
    try {
      const r = await jget('/api/providers');
      S.provStatus = r.status;
      S.prov = r.ok ? r.data : null;
    } catch (_) { S.provStatus = 0; S.prov = null; }
    rebuildChoices();
  }
  async function loadProfiles() {
    try {
      const r = await jget('/api/profiles');
      S.profiles = r.ok ? profileChoices(r.data, Date.now() / 1000) : [];
    } catch (_) { S.profiles = []; }
    S.profile = profileSelection(S.profiles, S.profile, profileAvailable(S.caps));
  }
  function rebuildChoices() {
    S.choices = routeChoices(S.prov, connectOf());
    const sel = routeSelection(S.choices, S.route, S.model, S.effort);
    S.route = sel.route; S.model = sel.model; S.effort = sel.effort;
  }
  async function refreshAll() {
    await Promise.all([loadCaps(), loadProviders()]);
    await loadProfiles();
    renderAll();
  }

  // 개발 모드(대시보드 하단 줄의 UI 스위치, app.js 의 WaskDash.dev). 꺼짐(기본)이면 모델·추론 깊이 선택을 보이지도 보내지도 않는다. 화면 한정이며 서비스 API 는 그대로다.
  const devOn = () => !!(window.WaskDash.dev && window.WaskDash.dev.isOn());

  // ------------------------------------------------------------------ 보내기·중지
  function currentBlock() {
    const c = S.route ? S.choices.find((x) => x.id === S.route) : null;
    const dr = defaultReady(S.prov, connectOf());
    return sendBlock({
      noService: S.capsStatus === 404, text: S.els.text ? S.els.text.value : '', textMax: textMax(), route: S.route,
      routeBlocked: S.route && (!c || !c.enabled) ? '고른 경로를 지금은 쓸 수 없습니다. 기본 경로로 보내세요.' : '', ready: dr.ready, reason: dr.reason,
    });
  }
  const hasText = () => !!S.els.text && !!str(S.els.text.value).trim();
  const busy = () => S.sending || !!activeTurn();
  const canSend = () => hasText() && !busy() && currentBlock() === null;

  async function post(url, body) {
    const r = await window.WaskDash.writeFetch(url, {
      method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    let data = null;
    try { data = await r.json(); } catch (_) { /* 본문이 JSON 이 아님 */ }
    return { r, data };
  }
  async function submit() {
    if (!canSend()) return;
    const text = str(S.els.text.value).trim();
    S.items = S.items.filter((i) => i.kind !== 'error');
    const local = localState();
    const body = askBody({ text, session: S.session, route: S.route, model: S.model, effort: S.effort, devMode: devOn(), localToggle: local.toggle && local.present, localOn: S.localOn,
      profileOk: profileAvailable(S.caps), profile: S.profile });
    S.sending = true;
    renderAll();
    try {
      const { r, data } = await post('/api/playground/ask', body);
      if (!r.ok || !data || typeof data.qid !== 'string') {
        const e = askError(r.status, data, r.headers.get('Retry-After'));
        addItem({ kind: 'error', text: e.text, link: e.link });
        if (data && (data.error === 'profile_not_found' || data.error === 'profile_unavailable')) { await loadCaps(); await loadProfiles(); }
      } else {
        const turn = newTurn(data, text);
        S.session = turn.session || S.session;
        addItem({ kind: 'user', text });
        addItem({ kind: 'turn', turn });
        S.els.text.value = '';
        if (isFinal(turn.status)) fetchDetail(turn.qid);
      }
    } catch (_) {
      addItem({ kind: 'error', text: '서비스에 연결하지 못했습니다. 서비스가 켜져 있는지 확인하세요.', link: '' });
    }
    S.sending = false;
    renderAll();
    S.els.text.focus();
  }
  async function stop() {
    const t = activeTurn();
    if (!t) return;
    try {
      const { r, data } = await post('/api/playground/cancel', { qid: t.qid });
      if (r.ok && data && typeof data.result === 'string') {
        t.cancel = data.result;
        // 서버는 중지한 질문을 끝까지 돌리고 그동안 같은 대화가 바쁘다: 다음 질문은 새 대화로 보낸다
        if (turnStopped(t)) S.session = null;
        if (data.result === 'skipped') { t.status = 'error'; t.err = t.err || 'giveup'; }
        if (data.result === 'finished') fetchDetail(t.qid);
      } else {
        addItem({ kind: 'error', text: `중지하지 못했습니다(${r.status}).`, link: '' });
      }
    } catch (_) {
      addItem({ kind: 'error', text: '서비스에 연결하지 못해 중지하지 못했습니다.', link: '' });
    }
    renderAll();
    S.els.text.focus();
  }
  async function fetchDetail(qid) {
    const t = turnOf(qid);
    if (!t) return;
    try {
      const r = await jget(`/api/query/${encodeURIComponent(qid)}`);
      if (r.ok && r.data && r.data.qid === qid) { t.detail = r.data; t.status = str(r.data.status) || t.status; if (r.data.err) t.err = str(r.data.err); }
    } catch (_) { /* 다음 이벤트나 폴링이 다시 읽는다 */ }
    renderAll();
  }
  function newChat() {
    S.items = []; S.session = null; S.announced = new Map(); S.logSig = '';
    renderAll();
    S.els.text.focus();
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
      let wasFinal = false;
      for (const q of list) {
        const t = turnOf(q);
        if (!t) continue;
        if (isFinal(t.status) && !t.detail) fetchDetail(q);
        if (isFinal(t.status) && !t.finalSeen) { t.finalSeen = true; wasFinal = true; }
      }
      renderAll();
      if (wasFinal) loadCaps().then(renderBar);
    }, 60);
  }
  function onEvent(name) {
    return (d) => {
      if (!d || typeof d !== 'object' || !isPgQid(d.qid)) return;
      const t = turnOf(d.qid);
      if (t && applyEvent(t, name, d)) flushSoon(d.qid);
    };
  }
  // SSE 를 놓쳤을 때의 보충: 진행 중인 질문의 기록이 끝났으면 가져온다
  async function pollTurn(t) {
    try {
      const r = await jget(`/api/query/${encodeURIComponent(t.qid)}`);
      if (r.ok && r.data && isFinal(r.data.status)) { t.detail = r.data; t.status = r.data.status; if (r.data.err) t.err = str(r.data.err); flushSoon(t.qid); }
    } catch (_) { /* 다음 간격에 다시 */ }
  }

  // ------------------------------------------------------------------ 그리기: 상단 바
  function selectLabeled(label, id, control) {
    return h('div', { class: 'pg-pick' }, h('label', { for: id, class: 'pg-label', text: label }), control);
  }
  function buildBar() {
    const e = S.els;
    e.route = h('select', { id: 'pg-route', class: 'pg-select', 'aria-describedby': 'pg-bar-note' });
    e.model = h('select', { id: 'pg-model', class: 'pg-select', 'aria-describedby': 'pg-bar-note' });
    e.route.addEventListener('change', () => {
      const sel = routeSelection(S.choices, e.route.value, null, null);
      S.route = sel.route; S.model = sel.model; S.effort = sel.effort;
      renderAll();
    });
    e.model.addEventListener('change', () => { S.model = e.model.value === '' ? null : e.model.value; renderBar(); });
    e.effort = h('select', { id: 'pg-effort', class: 'pg-select', 'aria-describedby': 'pg-bar-note' });
    e.effort.addEventListener('change', () => { S.effort = e.effort.value === '' ? null : e.effort.value; renderBar(); });
    e.profile = h('select', { id: 'pg-profile', class: 'pg-select', 'aria-describedby': 'pg-prof-note' });
    e.profile.addEventListener('change', () => { S.profile = profileSelection(S.profiles, e.profile.value, profileAvailable(S.caps)); renderBar(); });
    e.profNote = h('p', { class: 'pg-bar-note', id: 'pg-prof-note', hidden: true });
    e.usage = h('div', { class: 'pg-usage', hidden: true, 'aria-live': 'off' });
    e.fresh = h('button', { type: 'button', class: 'btn btn-ghost pg-new', on: { click: newChat } }, '새 대화');
    e.note = h('p', { class: 'pg-bar-note', id: 'pg-bar-note' });
    e.sessVal = null;
    e.sess = h('p', { class: 'pg-sess', hidden: true });
    return h('header', { class: 'pg-bar' },
      h('div', { class: 'pg-bar-row' }, selectLabeled('경로', 'pg-route', e.route), e.modelPick = selectLabeled('모델', 'pg-model', e.model), e.effortPick = selectLabeled('추론 깊이', 'pg-effort', e.effort),
        e.profPick = selectLabeled('사용자 정보', 'pg-profile', e.profile), e.usage, e.fresh), e.note, e.profNote, e.sess);
  }
  // 선택한 경로(없으면 지금 쓰는 경로)의 구독 사용량 작은 막대. 값을 모르는 서비스·경로면 숨긴다
  function renderUsage() {
    const e = S.els;
    const U = window.WaskUsage;
    const v = U && e.usage ? U.pick(S.route || U.activeId()) : null;
    const sig = v ? JSON.stringify([v, Math.floor(U.nowSec() / 60)]) : '';
    if (e.usageSig === sig) return;
    e.usageSig = sig;
    e.usage.replaceChildren(...(v ? [U.lineEl(v)] : []));
    e.usage.hidden = !v;
  }
  function renderBar() {
    const e = S.els;
    if (!e.route) return;
    e.route.replaceChildren(h('option', { value: '', text: DEFAULT_ROUTE_LABEL }),
      ...S.choices.map((c) => h('option', { value: c.id, disabled: c.enabled ? null : true, text: `${c.label} — ${c.reason}` })));
    e.route.value = S.route;
    const c = S.route ? S.choices.find((x) => x.id === S.route) : null;
    if (c && c.models.length) {
      e.model.replaceChildren(...c.models.map((m) => h('option', { value: m.id === null ? '' : m.id, text: `${m.label}${m.res ? ` · ${m.res}` : ''}` })));
      e.model.value = S.model === null ? '' : S.model;
      e.model.disabled = c.models.length < 2;
    } else {
      e.model.replaceChildren(h('option', { value: '', text: c ? '모델 기본' : '설정에서 고른 모델' }));
      e.model.disabled = true;
    }
    const dev = devOn();
    e.modelPick.hidden = !dev;                                                                 // 개발 모드가 꺼지면 모델·깊이 선택은 화면에 두지 않는다(경로 선택은 그대로)
    const hasEffort = !!(c && c.efforts.length > 1);                                           // 깊이를 고를 수 없는 경로(claude.oauth)는 화면에 두지 않는다
    e.effortPick.hidden = !(dev && hasEffort);
    if (hasEffort) {
      e.effort.replaceChildren(...c.efforts.map((x) => h('option', { value: x.id, text: `${x.label}${x.res ? ` · ${x.res}` : ''}` })));
      e.effort.value = S.effort === null ? defaultEffort(c) : S.effort;
    }
    // 사용자 정보: 서비스가 받을 때만 보인다. 바뀔 때만 다시 만든다(열린 목록이 주기적 새로고침에 닫히지 않게)
    const profOk = profileAvailable(S.caps);
    e.profPick.hidden = !profOk;
    const psig = JSON.stringify(S.profiles);
    if (e.profSig !== psig) {
      e.profSig = psig;
      e.profile.replaceChildren(h('option', { value: '', text: '없음' }), ...S.profiles.map((p) => h('option', { value: p.id, text: p.label })));
    }
    e.profile.value = S.profile;
    e.profile.disabled = !S.profiles.length;
    const pnote = profOk ? profileNote(S.profile, S.route, S.prov) : '';
    e.profNote.textContent = pnote;
    e.profNote.hidden = !pnote;
    const parts = [routeNote(S.choices, S.route, S.model, S.prov, S.effort, devOn())];
    if (c && c.warn) parts.push(c.warn);
    const U = window.WaskUsage;      // 사용량 조회가 한도 도달을 알려 주면 질의 전에도 한 줄 경고(보내기는 막지 않는다)
    const uw = U && U.sendWarning ? U.sendWarning(U.pick(S.route || U.activeId()), U.nowSec()) : '';
    if (uw && !(c && c.warn === LIMIT_WARN)) parts.push(uw);
    if (routeWebOff(S.choices, S.route, S.prov)) parts.push(WEB_OFF_NOTE);
    if (S.provStatus && !S.prov && !S.choices.length) parts.push('경로 목록을 읽지 못했습니다.');
    parts.push(CACHE_NOTE);
    e.note.textContent = parts.filter(Boolean).join(' ');
    e.fresh.disabled = !S.items.length && !S.session;
    renderUsage();
    // 대화 번호(세션 코드): 바뀔 때만 다시 만든다(복사 버튼의 안내 글자와 글 선택이 주기적 새로고침에 지워지지 않게)
    if (e.sessVal !== (S.session || null)) {
      e.sessVal = S.session || null;
      e.sess.replaceChildren(...(e.sessVal ? [idChip('대화 번호', e.sessVal)] : []));
      e.sess.hidden = !e.sessVal;
    }
  }

  // ------------------------------------------------------------------ 그리기: 대화 열
  function linkEl(kind) {
    return h('a', { class: 'btn btn-ghost btn-sm pg-link', href: '?view=providers', text: LINK_TEXT[kind] || '모델 선택' });
  }
  const CONF_LOW = '신뢰 낮음';
  function answerBubble(t) {
    const rec = turnRec(t);
    const ents = t.detail && t.detail.entities;
    const active = turnActive(t);
    const stopped = turnStopped(t);
    const kids = [];
    const lines = stopped ? [] : turnLines(t);
    const head = str(rec.headline);
    if (head && !active && !stopped) kids.push(h('p', { class: 'pg-headline', text: lineText(head, ents) }));
    if (lines.length) kids.push(h('ul', { class: 'pg-lines' }, lines.map((l) => h('li', { text: lineText(l, ents) }))));
    if (active) {
      const p = t.progress;
      const label = `${stageName(t.stage)}${p && p.label ? ` · ${p.label}` : ''}`;
      kids.push(h('p', { class: 'pg-typing', 'aria-hidden': 'true' }, h('span', { class: 'pg-dots' }, h('i'), h('i'), h('i')), h('span', { class: 'pg-typing-text', text: label })));
    }
    const detail = turnErrDetail(t);
    if (stopped) kids.push(h('p', { class: 'pg-stopped', text: cancelText(t.cancel) }));
    else if (t.status === 'error') {
      kids.push(h('p', { class: 'pg-err', role: 'alert' }, recErrorText(t.err) || '답을 만들지 못했습니다.', t.err ? h('span', { class: 'pg-code', text: ` (${t.err})` }) : null));
      if (detail) kids.push(h('p', { class: 'pg-detail', text: detail }));
    }
    const foot = [];
    // 오류 코드가 있는데 답은 나온 경우(확인된 사실로 답함 등): 코드와 상세를 작게 남긴다
    const lim = rec.limit && typeof rec.limit === 'object' && window.WaskUsage ? window.WaskUsage.limitBadge(rec.limit, window.WaskUsage.nowSec()) : null;
    if (!active && !stopped && t.status === 'done' && lim) foot.push(h('span', { class: 'chip limit-hit', title: lim.long, text: `⊘ ${lim.short}` }));
    if (!active && !stopped && t.status === 'done' && t.err) foot.push(h('span', { class: 'pg-code', title: recErrorText(t.err), text: `${t.err}${detail ? ` · ${detail}` : ''}` }));
    if (!active && !stopped && t.status === 'done' && !lim && noToolAnswer(t)) foot.push(h('span', { class: 'pg-lowconf', title: '도구를 쓰지 않고 만든 답입니다.', text: CONF_LOW }));
    if (!active && !stopped && num(rec.ms) !== null && t.status === 'done') foot.push(h('span', { class: 'pg-ms', text: fmtMs(rec.ms) }));
    if (foot.length) kids.push(h('p', { class: 'pg-foot' }, foot));
    kids.push(h('p', { class: 'pg-idrow' }, idChip('요청 번호', t.qid, h('a', { class: 'pg-idlink', href: `/api/query/${encodeURIComponent(t.qid)}`, target: '_blank', rel: 'noopener', text: '기록' }))));
    return h('div', { class: 'pg-bubble pg-bubble-a', 'data-qid': t.qid }, kids);
  }
  function itemEl(item) {
    if (item.kind === 'user') return h('div', { class: 'pg-msg pg-msg-u' }, h('p', { class: 'pg-bubble pg-bubble-q', text: item.text }));
    if (item.kind === 'turn') return h('div', { class: 'pg-msg pg-msg-a' }, h('span', { class: 'pg-who', text: '와스크' }), answerBubble(item.turn));
    return h('div', { class: 'pg-msg pg-msg-a' }, h('div', { class: 'pg-bubble pg-bubble-e', role: 'alert' }, h('p', { class: 'pg-err-text', text: item.text }), item.link ? linkEl(item.link) : null));
  }
  function emptyState() {
    const e = S.els;
    const btns = EXAMPLES.map((q) => h('button', { type: 'button', class: 'btn btn-ghost pg-example', text: q, on: { click: () => {
      e.text.value = q; renderComposer(); e.text.focus();
    } } }));
    return h('div', { class: 'pg-empty' },
      h('p', { class: 'pg-empty-line', text: '게임 질문을 입력하면 와스크가 답합니다.' }), h('div', { class: 'pg-examples' }, btns));
  }
  // 막힌 사유는 눌러 보지 않아도 대화 열 맨 아래에 말풍선으로 보인다
  function blockEl(b) {
    return h('div', { class: 'pg-msg pg-msg-a pg-msg-block' }, h('div', { class: 'pg-bubble pg-bubble-e', role: 'status' }, h('p', { class: 'pg-err-text', text: b.text }), b.link ? linkEl(b.link) : null));
  }
  function announce(t) {
    const key = `${t.qid}:${t.status}:${t.cancel}`;
    if (S.announced.get(t.qid) === key) return;
    S.announced.set(t.qid, key);
    if (isFinal(t.status) || turnStopped(t)) S.els.sr.textContent = t.status === 'done' ? '답이 도착했습니다.' : '질문이 끝났습니다.';
  }
  // 바뀐 것이 없으면 다시 그리지 않는다(주기적 새로고침이 초점이나 글 선택을 깨지 않게)
  function logSignature(blk) {
    return JSON.stringify([S.items.map((i) => (i.kind === 'turn'
      ? [i.id, i.turn.status, i.turn.stage, i.turn.cancel, i.turn.err, i.turn.progress && i.turn.progress.label, turnLines(i.turn).join('|'), i.turn.detail ? 1 : 0, i.turn.facts.length]
      : [i.id, i.text, i.link])), blk ? blk.text : '']);
  }
  function renderLog() {
    const log = S.els.log;
    const b = currentBlock();
    const sig = logSignature(b);
    for (const t of turns()) announce(t);
    if (sig === S.logSig) return;
    S.logSig = sig;
    const near = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    const kids = S.items.map(itemEl);
    if (!S.items.length) kids.push(emptyState());
    if (b) kids.push(blockEl(b));
    log.replaceChildren(...kids);
    if (near) log.scrollTop = log.scrollHeight;
  }

  // ------------------------------------------------------------------ 그리기: 입력창
  function buildComposer() {
    const e = S.els;
    e.text = h('textarea', { id: 'pg-text', class: 'pg-text', rows: '1', autocomplete: 'off', spellcheck: 'false', 'aria-label': '질문', placeholder: '질문을 입력하세요(Enter 전송, Shift+Enter 줄바꿈)' });
    e.text.addEventListener('input', renderComposer);
    e.text.addEventListener('keydown', (ev) => {
      const act = keyAction({ key: ev.key, shiftKey: ev.shiftKey, isComposing: ev.isComposing, keyCode: ev.keyCode, active: busy(), canSend: canSend() });
      if (act === 'pass') return;
      ev.preventDefault();
      if (act === 'send') submit();
      else if (act === 'stop') stop();
    });
    e.send = h('button', { type: 'button', class: 'pg-send', 'aria-label': '보내기', on: { click: () => { if (activeTurn()) stop(); else submit(); } } },
      h('span', { class: 'pg-send-ic', 'aria-hidden': 'true' }));
    e.local = h('span', { class: 'pg-local', id: 'pg-local' });
    e.localSwitch = h('button', { type: 'button', class: 'pg-switch', role: 'switch', 'aria-checked': 'true', 'aria-labelledby': 'pg-local', hidden: true,
      on: { click: () => { S.localOn = !S.localOn; renderComposer(); } } }, h('span', { class: 'pg-switch-knob', 'aria-hidden': 'true' }));
    e.count = h('span', { class: 'pg-count', id: 'pg-count' });
    e.sr = h('p', { class: 'pg-sr-only', role: 'status', 'aria-live': 'polite' });
    return h('div', { class: 'pg-compose' },
      h('div', { class: 'pg-input-box' }, e.text, e.send),
      h('div', { class: 'pg-compose-foot' }, e.local, e.localSwitch, e.count), e.sr);
  }
  function renderComposer() {
    const e = S.els;
    if (!e.send) return;
    const active = !!activeTurn();
    const stoppable = active;
    e.text.maxLength = textMax();
    e.text.rows = Math.min(6, Math.max(1, str(e.text.value).split('\n').length));
    e.send.classList.toggle('pg-send-stop', stoppable);
    e.send.setAttribute('aria-label', stoppable ? '중지' : S.sending ? '보내는 중' : '보내기');
    e.send.setAttribute('title', stoppable ? '중지(Esc)' : '보내기(Enter)');
    e.send.setAttribute('aria-disabled', String(!stoppable && !canSend()));
    e.text.setAttribute('aria-busy', String(active));
    const ls = localState();
    e.local.textContent = localDataText(ls, S.localOn);
    e.localSwitch.hidden = !(ls.toggle && ls.present);
    e.localSwitch.setAttribute('aria-checked', String(S.localOn));
    const len = str(e.text.value).length;
    e.count.textContent = len ? `${len}/${textMax()}` : '';
    e.count.classList.toggle('pg-count-over', len > textMax());
  }

  // ------------------------------------------------------------------ 조립
  function renderAll() {
    renderBar(); renderLog(); renderComposer();
  }
  function build(body) {
    const e = S.els;
    e.log = h('div', { class: 'pg-log', role: 'log', 'aria-live': 'off', 'aria-label': '대화', tabindex: '0' });
    const root = h('div', { class: 'pg-root' }, buildBar(), e.log, buildComposer());
    root.addEventListener('keydown', (ev) => {
      if (ev.target === e.text) return;       // 입력창의 키는 위에서 처리한다
      if (keyAction({ key: ev.key, active: !!activeTurn(), canSend: false }) === 'stop') { ev.preventDefault(); stop(); }
    });
    body.replaceChildren(root);
  }

  window.WaskDash.registerView('playground', (body) => {
    build(body);
    renderAll();
    if (window.WaskUsage) window.WaskUsage.subscribe(() => renderUsage());
    if (window.WaskDash.dev) window.WaskDash.dev.subscribe(() => renderBar());   // 하단 줄의 개발 모드 전환
    for (const name of ['query', 'stage', 'progress', 'part', 'answer']) window.WaskDash.onSse(name, onEvent(name));
    refreshAll();
    S.els.text.focus();
    setInterval(() => { if (!document.hidden) { Promise.all([loadProviders(), loadCaps()]).then(loadProfiles).then(() => { renderBar(); renderComposer(); renderLog(); }); } }, REFRESH_MS);
    setInterval(() => {
      for (const t of turns()) if (turnActive(t) && Date.now() / 1000 - t.t0 > POLL_MS / 1000) pollTurn(t);
    }, POLL_MS);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshAll(); });
  });
})();
