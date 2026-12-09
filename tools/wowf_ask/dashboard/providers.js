/* 모델 선택 보기 (docs/36e 5.3, 5.5). `?view=providers`.
 * app.js 가 만든 등록부(window.WaskDash)에 자신을 등록한다. app.js 의 함수는 쓰지 않고, 도움 함수는 이 파일 안에 작게 둔다.
 * 모델·서비스에서 온 문자열은 모두 textContent/텍스트 노드로만 넣는다(HTML 문자열 삽입 API, 인라인 스타일 속성 없음. CSP style-src 'self').
 * 화면에는 비밀(토큰, 승인 코드, 계정 정보)을 표시하지 않는다. 서비스도 응답에 넣지 않는다.
 * 쓰기 요청은 WaskDash.writeFetch(P5a 토큰)로만 보낸다.
 */
'use strict';

(() => {
  if (!window.WaskDash) return;

  // ------------------------------------------------------------------ 문구
  const SETUP_LATER_KEY = 'wowf-setup-later';        // app.js 의 가드가 같은 키를 읽는다
  const GUIDE_CLOSED_KEY = 'wowf-onboard-closed';    // 시작 안내 카드를 이번 세션에 닫았다('1', sessionStorage). 닫아도 `시작 안내 보기` 로 다시 연다
  const POLL_STATUS_MS = 5000;                       // 터미널 로그인 뒤 상태 다시 읽기(캐시만 읽는 GET)
  const POLL_STATUS_MAX_MS = 5 * 60 * 1000;
  const POLL_LOGIN_MS = 2000;                        // 브라우저 로그인 진행 상태
  const BADGE = {
    experimental: ['실험', 'pv-badge-warn', '약관·계정 위험이 있는 경로입니다. 선택하기 전에 안내를 확인합니다.'],
    recommended: ['권장', 'pv-badge-good', '처음 쓰는 경우 이 경로를 권장합니다.'],
    active: ['사용 중', 'pv-badge-active', '지금 질문에 쓰는 경로입니다.'],
  };
  const DESC = {
    'claude.oauth': '이 앱이 브라우저 로그인으로 받은 토큰으로 Claude 를 직접 부릅니다.',
    'claude.cli': '이 PC 에 설치된 Claude Code CLI 를 실행합니다.',
    'gemini.agy': '이 PC 에 설치된 Antigravity CLI 를 실행합니다. 질문과 맥락이 Google 로 전송됩니다.',
    'codex.cli': '이 PC 에 설치된 Codex CLI 를 실행합니다. 질문과 맥락이 OpenAI 로 전송됩니다.',
  };
  const INSTALL = {
    'claude.cli': 'Claude Code CLI 를 설치하고 PATH 에 추가한 뒤 `연결 확인`을 누르세요.',
    'gemini.agy': 'Antigravity CLI(`agy`)를 설치하고 PATH 에 추가한 뒤 `연결 확인`을 누르세요.',
    'codex.cli': 'Codex CLI 를 설치하고 PATH 에 추가한 뒤 `연결 확인`을 누르세요.',
  };
  const REASON = {
    no_selection: '사용할 모델 경로를 고르세요.',
    notice_required: '고른 경로의 안내를 확인하세요.',
    not_installed: '고른 경로의 CLI 가 설치돼 있지 않습니다.',
    version_unsupported: '고른 경로의 CLI 버전이 지원 범위 밖입니다.',
    policy_blocked: '고른 경로를 지금 쓸 수 없습니다.',
    logged_out: '고른 경로에 로그인하세요.',
    expired: '고른 경로의 로그인이 만료됐습니다. 다시 로그인하세요.',
    unknown: '모델 경로의 상태를 확인하지 못했습니다.',
    not_eligible: '고른 경로는 아직 활성 경로로 쓸 수 없습니다.',
    unavailable: '고른 경로를 이 빌드에서는 쓸 수 없습니다.',
    adapter_missing: '고른 경로를 이 빌드에서는 쓸 수 없습니다.',
    model_unresolved: '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.',
  };
  // 서비스 오류 코드 -> 한 줄 안내. 모르는 코드는 서비스가 준 한 줄 메시지, 그것도 없으면 상태 코드만 보인다
  const API_ERR = {
    rev_conflict: '다른 곳에서 설정이 바뀌어 다시 읽었습니다. 이 경로를 한 번 더 고르세요.',
    not_eligible: '이 경로는 아직 활성 경로로 고를 수 없습니다.',
    policy_blocked: '이 경로는 지금 사용할 수 없습니다.',
    invalid: '선택한 경로나 모델이 맞지 않습니다.',
    not_installed: 'CLI 가 설치돼 있지 않습니다.',
    login_in_progress: '이미 로그인이 진행 중입니다.',
    unknown_route: '알 수 없는 경로입니다.',
    version_mismatch: '안내 문안이 바뀌었습니다. 다시 확인해 주세요.',
    bad_state: '진행 중인 로그인과 맞지 않는 요청입니다.',
    bad_code: '코드 형식이 맞지 않습니다. 다시 붙여 넣어 주세요.',
    not_implemented: '이 경로의 로그인은 아직 준비되지 않았습니다.',     // 로그인 문맥. 로그아웃은 LOGOUT_ERR 가 먼저 받는다
    adapter_missing: '이 빌드에는 이 경로의 연결 어댑터가 없습니다.',
    model_unresolved: '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.',
    bad_token: '요청 토큰이 맞지 않습니다. 페이지를 새로 고치세요.',
  };
  const LOGIN_ERR = {
    login_cancelled: '로그인을 취소했습니다.',
    login_timeout: '로그인 시간이 지났습니다.',
    login_state_mismatch: '로그인 응답이 이 요청과 맞지 않아 버렸습니다.',
    invalid_code: '승인 코드가 맞지 않거나 만료됐습니다. 다시 로그인해 새 코드를 받으세요.',
    token_exchange_failed: '승인 코드로 로그인을 마치지 못했습니다. 잠시 뒤 다시 시도하세요.',
    cancelled: '승인 코드를 받지 못해 로그인이 끝났습니다.',
    auth_failed: 'Google 로그인을 마치지 못했습니다. 다시 시도하거나 `코드로 로그인`을 누르세요.',
    acp_unsupported: '이 Antigravity 는 자동 로그인을 지원하지 않습니다. `코드로 로그인`을 누르세요.',
  };
  // 자동 로그인(receive=acp)에서 같은 사유 코드의 문구가 다른 것
  const LOGIN_ERR_ACP = {
    cancelled: '브라우저에서 로그인을 취소했습니다.',
    login_failed: '로그인은 끝났지만 로그인 상태를 확인하지 못했습니다. `연결 확인`을 누르거나 다시 시도하세요.',
  };
  // 창 없는 로그인이 안 될 때(실패·시간 초과, 또는 CLI 가 인증 주소를 내지 않을 때) 보이는 수동 로그인 안내(경로별)
  const MANUAL_LOGIN = {
    'gemini.agy': '창 없는 로그인이 되지 않으면 터미널에서 `agy` 를 실행해 Google 계정으로 로그인한 뒤 `연결 확인` 버튼을 누르세요. 터미널에서 `agy acp --login` 으로도 로그인할 수 있습니다.',
  };
  const LOGOUT_ERR = {
    not_implemented: '이 경로는 와스크에서 로그아웃할 수 없습니다. agy 를 실행해 /logout 을 입력하세요.',
  };
  const DAY = 86400;

  // ------------------------------------------------------------------ 도움 함수
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') el.textContent = String(v);
      else if (k === 'on') for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
      else if (k === 'value') el.value = String(v);   // 붙여넣은 승인 코드가 속성(DOM 문자열)으로 남지 않게 속성이 아닌 값으로 넣는다
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const k of kids.flat(Infinity)) {
      if (k === null || k === undefined || k === false) continue;
      el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
    }
    return el;
  }
  const str = (v) => (v === null || v === undefined ? '' : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
  const nowSec = () => Date.now() / 1000;
  const pad = (n) => String(n).padStart(2, '0');
  // `...` 로 감싼 조각은 <code> 로 보인다(명령 이름·환경 변수 이름 같은 짧은 식별자)
  function rich(text) {
    return str(text).split('`').map((part, i) => (i % 2 ? h('code', { text: part }) : part));
  }
  function fmtDays(sec) {
    const d = Math.ceil(sec / DAY);
    return d <= 0 ? '오늘' : `${d}일`;
  }
  function expiryText(st) {
    const at = num(st.expires_at);
    if (at === null) return '';
    const left = at - nowSec();
    if (left <= 0) return '만료됨';
    return `만료 ${fmtDays(left)} 전`;
  }
  function ver(st) { return st.version ? `v${st.version}` : ''; }
  function fmtClock(sec) { const d = new Date(sec * 1000); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; }

  const isUnavailable = (r) => !!(r && r.status && r.status.state === 'unavailable');

  // 경로 상태 -> [표시 문구, 종류(ok|warn|err|idle)]. 모르는 값은 원문 코드를 그대로 보인다(영어 키는 괄호 안)
  function stateText(r) {
    const st = r.status || {};
    const parts = (head, ...rest) => [head, ...rest.filter(Boolean)].join(' · ');
    switch (st.state) {
      case 'not_installed': return [parts('설치 안 됨'), 'err'];
      case 'version_unsupported': return [parts('지원하지 않는 버전', ver(st)), 'err'];
      case 'logged_out': return [parts('로그아웃'), 'warn'];
      case 'logging_in': return [parts('로그인 진행 중'), 'warn'];
      case 'logged_in': return [parts('로그인됨', expiryText(st), ver(st)), 'ok'];
      case 'expiring': return [parts('곧 만료', expiryText(st), ver(st)), 'warn'];
      case 'expired': return [parts('만료됨 · 다시 로그인 필요', ver(st)), 'err'];
      case 'rate_limited': {    // 리셋 시각(status.resets_at)이 있으면 "사용 한도에 도달함 · 12/15 14:17 리셋(6일 16시간 뒤)"
        const U = window.WaskUsage;
        return [parts(U && U.limitStatusText ? U.limitStatusText(st, U.nowSec()) : '사용 한도에 도달함', ver(st)), 'warn'];
      }
      case 'policy_blocked': return [parts('사용할 수 없음'), 'err'];
      case 'unavailable':   // 이 빌드에 이 경로의 어댑터가 없다(사유 adapter_missing). 로그인·확인·선택 버튼은 모두 꺼진다
        return [str(st.message) || (st.reason === 'adapter_missing' ? (r.id === 'claude.oauth' ? '이 빌드에는 Claude 구독 연결 어댑터가 없습니다' : '이 빌드에는 이 경로의 연결 어댑터가 없습니다') : '이 빌드에서는 쓸 수 없음'), 'idle'];
      case 'unknown':
        return [r.id === 'gemini.agy' ? '확인 안 됨(첫 질문 뒤 표시)' : parts('확인하지 못함', ver(st)), 'idle'];
      default: return [`확인하지 못한 상태(${str(st.state) || '없음'})`, 'idle'];
    }
  }

  // ------------------------------------------------------------------ 상태
  const P = {
    root: null, grid: null, banner: null, foot: null, dialogHost: null,
    data: null, loadErr: '', loading: true, sig: '',
    usage: null,           // GET /api/usage 응답(usage.js 가 20초마다 갱신). 없으면 사용량 블록을 그리지 않는다
    menu: null,            // `⋯` 메뉴가 열린 경로 id
    pick: {},              // route id -> 화면에서 고른 모델 id(저장 전)
    pickEffort: {},        // route id -> 화면에서 고른 추론 깊이 id(저장 전)
    busy: {},              // route id -> 진행 중인 동작 이름
    notes: {},             // route id -> {text, kind}
    flow: {},              // route id -> 로그인 흐름 {kind: terminal|manual|browser|web, url?, ...}
    code: {},              // route id -> 붙여넣는 중인 코드(다시 그려도 입력을 유지)
    last: '',              // 마지막 기록(footer)
    timers: { status: null, login: {} },
    fromSetup: false, back: '', guideForce: false, guideShut: false, install: {}, pendingFk: null, forceFk: null, rendering: false, pollSince: 0, pollGiveUp: false,
    fetch: { info: null, job: null, timer: null },   // 공식 claude 받기(claude.cli 만): GET …/install 의 정보와 진행 중 작업
  };
  const qs = new URLSearchParams(location.search);

  // ------------------------------------------------------------------ API
  async function jget(url) {
    const r = await fetch(url, { cache: 'no-store' });
    const d = await r.json().catch(() => null);
    return { status: r.status, ok: r.ok, body: d };
  }
  async function jpost(url, payload) {
    const r = await window.WaskDash.writeFetch(url, {
      method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload || {}),
    });
    const d = await r.json().catch(() => null);
    return { status: r.status, ok: r.ok, body: d };
  }
  function errLine(res, table) {
    const b = res.body || {};
    if (res.status === 429) return '요청이 너무 잦습니다. 잠시 뒤 다시 시도하세요.';
    if (table && table[b.error]) return table[b.error];
    return API_ERR[b.error] || (typeof b.message === 'string' && b.message) || `요청을 처리하지 못했습니다(상태 코드 ${res.status}).`;
  }
  const routeById = (id) => arr(P.data && P.data.routes).find((r) => r.id === id) || null;
  function note(id, text, kind) { P.notes[id] = text ? { text, kind: kind || '' } : null; }

  async function load(quiet) {
    try {
      const res = await jget('/api/providers');
      if (!res.ok || !res.body || !Array.isArray(res.body.routes)) {
        P.loadErr = res.status === 404
          ? '서비스가 모델 선택 기능을 지원하는 버전이 아닙니다. 와스크를 업데이트하세요.'
          : '서비스에서 모델 선택 정보를 읽지 못했습니다. 서비스가 실행 중인지 확인하세요.';
        P.data = res.ok ? P.data : null;
      } else {
        P.loadErr = '';
        P.data = res.body;
      }
    } catch (_) {
      P.loadErr = '서비스에 연결하지 못했습니다.';
    }
    P.loading = false;
    await loadFetchInfo();
    syncFlows();
    render(quiet);
    return P.data;
  }
  // 터미널 흐름(로그인·로그아웃)이 서비스 상태에 반영되면 안내를 닫는다. 기다리는 경로가 남아 있으면 5초마다 상태를 다시 읽는다
  function syncFlows() {
    for (const r of arr(P.data && P.data.routes)) {
      const f = P.flow[r.id];
      const st = r.status && r.status.state;
      if (!f || (f.kind !== 'terminal' && f.kind !== 'web') || Date.now() < f.since + 1500) continue;
      if (f.intent === 'login' && (st === 'logged_in' || st === 'expiring')) { delete P.flow[r.id]; note(r.id, '로그인을 확인했습니다.', 'ok'); P.last = `${r.label} 로그인 확인`; }
      if (f.intent === 'logout' && st === 'logged_out') { delete P.flow[r.id]; note(r.id, '로그아웃을 확인했습니다.', 'ok'); P.last = `${r.label} 로그아웃 확인`; }
    }
    const wait = !P.pollGiveUp && arr(P.data && P.data.routes).some((r) => (r.status && r.status.state === 'logging_in') || (P.flow[r.id] && (P.flow[r.id].kind === 'terminal' || P.flow[r.id].kind === 'web')));
    if (wait) startStatusPoll(); else stopStatusPoll();
  }
  function startStatusPoll() {
    if (P.timers.status) return;
    if (!P.pollSince) P.pollSince = Date.now();
    P.timers.status = setTimeout(async () => {
      P.timers.status = null;
      if (!document.body.contains(P.root)) return;
      if (Date.now() - P.pollSince > POLL_STATUS_MAX_MS) {
        P.pollGiveUp = true;
        P.pollSince = 0;
        for (const id of Object.keys(P.flow)) {
          const text = giveUpNote(P.flow[id].kind);
          if (text) { delete P.flow[id]; note(id, text, 'warn'); }
        }
        render();
        return;
      }
      await load(true);   // load -> syncFlows 가 계속할지 정한다
    }, POLL_STATUS_MS);
  }
  function stopStatusPoll() { if (P.timers.status) { clearTimeout(P.timers.status); P.timers.status = null; } P.pollSince = 0; }

  // ------------------------------------------------------------------ 안내(고지) 대화상자
  // 안내 문안은 서비스가 준다(notices). 확인은 서비스에 기록하고(ack) 문안 버전이 바뀌면 다시 받는다.
  function noticeOf(r) {
    const n = r.notice;
    if (!n) return null;
    const doc = (P.data.notices || {})[`${n.group}.${n.key}`];
    return doc ? { ...n, title: str(doc.title), body: str(doc.body), version: str(doc.version) } : { ...n, title: '안내', body: '', version: str(n.version) };
  }
  function openDialog(build) {
    return new Promise((resolve) => {
      const dlg = h('dialog', { class: 'pv-dialog', 'aria-modal': 'true' });
      const ae = document.activeElement;
      const back = P.pendingFk || (ae && ae.getAttribute && ae.getAttribute('data-fk'));   // 닫은 뒤 다시 그릴 때 대화상자를 연 컨트롤(예: 질문에 쓸 경로 라디오)로 포커스를 돌린다
      let result = false;
      const close = (v) => { result = v; if (dlg.open) dlg.close(); };
      build(dlg, close);
      dlg.addEventListener('close', () => { dlg.remove(); if (back) P.pendingFk = back; resolve(result); });
      dlg.addEventListener('cancel', () => { result = false; });
      P.dialogHost.appendChild(dlg);
      if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.setAttribute('open', '');
    });
  }
  // @pure-start ackpolicy  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다)
  // 안내 확인이 필요한가. 고르기(select)는 안내가 있고 아직 확인 전이면 필요하고, 로그인(login)은 위험 안내(notice)일 때만 필요하다.
  function needsAck(r, intent) {
    if (!r || !r.notice || r.notice.acked) return false;
    return intent === 'login' ? r.notice.group === 'notice' : true;
  }
  // @pure-end ackpolicy
  // 확인이 필요한 안내를 보이고, 확인하면 서비스에 기록한다. 이미 확인했거나 안내가 없으면 바로 true
  async function ensureAck(r) {
    if (!r.notice || r.notice.acked) return true;
    const n = noticeOf(r);
    const ok = await openDialog((dlg, close) => {
      const box = h('input', { type: 'checkbox', id: 'pv-ack-box' });
      const go = h('button', { type: 'button', class: 'btn', disabled: true, text: '확인하고 계속', on: { click: () => close(true) } });
      box.addEventListener('change', () => { go.disabled = !box.checked; });
      dlg.setAttribute('aria-labelledby', 'pv-dlg-title');
      dlg.appendChild(h('div', { class: 'pv-dlg-body' },
        h('h3', { id: 'pv-dlg-title', class: 'pv-dlg-title', text: n.title }),
        h('p', { class: 'pv-dlg-text', text: n.body }),
        h('label', { class: 'pv-ack', for: 'pv-ack-box' }, box, h('span', { text: '위 내용을 읽고 이해했습니다.' })),
        h('div', { class: 'pv-dlg-actions' }, go, h('button', { type: 'button', class: 'btn btn-ghost', text: '취소', on: { click: () => close(false) } }))));
      setTimeout(() => box.focus(), 0);
    });
    if (!ok) return false;
    const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/ack`, { group: n.group, version: n.version });
    if (!res.ok) {
      note(r.id, errLine(res), 'err');
      await load(true);
      return false;
    }
    P.last = `${r.label} 안내 확인`;
    await load(true);
    return true;
  }
  // 읽기 전용 안내 보기(확인 기록을 바꾸지 않는다)
  function showNotices(only) {
    const docs = P.data && P.data.notices ? Object.entries(P.data.notices) : [];
    const list = docs.filter(([k]) => !only || k === only);
    openDialog((dlg, close) => {
      dlg.setAttribute('aria-labelledby', 'pv-dlg-title');
      dlg.appendChild(h('div', { class: 'pv-dlg-body' },
        h('h3', { id: 'pv-dlg-title', class: 'pv-dlg-title', text: only ? str(list[0] && list[0][1].title) || '안내' : '전송 내용' }),
        list.length ? list.map(([k, d]) => h('section', { class: 'pv-dlg-sec' }, only ? null : h('h4', { class: 'pv-dlg-sub', text: str(d.title) }), h('p', { class: 'pv-dlg-text', text: str(d.body) })))
          : h('p', { class: 'pv-dlg-text', text: '표시할 안내가 없습니다.' }),
        h('p', { class: 'pv-dlg-text muted', text: '질문과 게임 맥락은 고른 경로의 회사로 전송됩니다. 토큰과 로그인 정보는 화면에 표시하지 않습니다.' }),
        h('div', { class: 'pv-dlg-actions' }, h('button', { type: 'button', class: 'btn', text: '닫기', on: { click: () => close(true) } }))));
    });
  }

  // ------------------------------------------------------------------ 동작
  function pickedModel(r) {
    const models = arr(r.models);
    const want = devOn() && Object.prototype.hasOwnProperty.call(P.pick, r.id) ? P.pick[r.id] : r.model;   // 개발 모드가 꺼지면 화면에서 고른 값은 무시하고 서비스가 기억한 값을 쓴다
    return models.some((m) => m.id === want) ? want : ((models.find((m) => m.default) || models[0] || {}).id ?? null);
  }
  // 추론 깊이: 그 경로가 내는 깊이 목록이 있을 때만 의미가 있다(없으면 null). 고른 값이 목록에 없으면 기본.
  function pickedEffort(r) {
    const efforts = arr(r.efforts);
    if (!efforts.length) return null;
    const want = devOn() && Object.prototype.hasOwnProperty.call(P.pickEffort, r.id) ? P.pickEffort[r.id] : r.effort;
    return efforts.some((e) => e.id === want) ? want : ((efforts.find((e) => e.default) || efforts[0] || {}).id ?? null);
  }
  async function act(r, name, fn) {
    if (P.busy[r.id]) return;
    const ae = document.activeElement;
    if (ae && ae.getAttribute && ae.getAttribute('data-fk')) P.pendingFk = ae.getAttribute('data-fk');
    P.busy[r.id] = name;
    note(r.id, '');
    render();
    try { await fn(); } catch (_) { note(r.id, '서비스에 연결하지 못했습니다.', 'err'); }
    delete P.busy[r.id];
    render();
  }

  async function useRoute(r, modelOverride, effortOverride) {
    await act(r, 'select', async () => {
      if (needsAck(r, 'select') && !(await ensureAck(r))) return;
      const cur = routeById(r.id) || r;
      const model = modelOverride !== undefined ? modelOverride : pickedModel(cur);
      const effort = effortOverride !== undefined ? effortOverride : pickedEffort(cur);
      const body = (rev) => (effort === null ? { route: r.id, model, rev } : { route: r.id, model, effort, rev });      // 깊이를 못 고르는 경로는 본문이 그대로다
      let res = await jpost('/api/providers/select', body(P.data.rev));
      if (res.status === 409 && res.body && res.body.error === 'notice_required') {
        await load(true);
        const again = routeById(r.id);
        if (again && again.notice) again.notice.acked = false;
        if (!(await ensureAck(again || r))) return;
        res = await jpost('/api/providers/select', body(P.data.rev));
      }
      if (res.ok) {
        delete P.pick[r.id];
        delete P.pickEffort[r.id];
        note(r.id, '이 경로를 사용하도록 저장했습니다.', 'ok');
        P.last = '경로 선택 성공';
      } else {
        note(r.id, errLine(res), res.body && res.body.error === 'rev_conflict' ? 'warn' : 'err');
        P.last = '경로 선택 실패';
      }
      await load(true);
    });
  }

  async function check(r) {
    await act(r, 'check', async () => {
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/check`, {});
      if (res.ok) { note(r.id, '연결을 확인했습니다.', 'ok'); P.last = `${r.label} 연결 확인`; } else note(r.id, res.status === 429 ? '확인은 10초에 한 번만 할 수 있습니다. 잠시 뒤 다시 누르세요.' : errLine(res), 'err');
      await load(true);
    });
  }

  // mode: 공급자의 보조 로그인 방식(gemini.agy 의 'code' = 승인 코드 붙여 넣기). 없으면 기본 로그인
  async function login(r, mode) {
    await act(r, 'login', async () => {
      if (needsAck(r, 'login') && !(await ensureAck(r))) return;   // 로그인 전에는 위험 안내(notice)만 요구한다. 전송 안내(transfer)는 경로를 고를 때 받는다(docs/36e 2.4)
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/login`, loginBody(mode));
      const b = res.body || {};
      const url = safeHttpsUrl(b.url);   // 서비스가 CLI 의 웹 인증 주소를 돌려주면 열리지 않을 때를 위해 링크로 둔다(https 만)
      const kind = classifyLogin(res.status, b, !!INSTALL[r.id]);
      if (kind === 'terminal') {
        P.flow[r.id] = { kind: 'terminal', intent: 'login', command: str(b.command), url, since: Date.now() };
        P.pollGiveUp = false;
        note(r.id, '터미널 창에서 로그인을 마친 뒤 `연결 확인`을 누르세요.', '');
        P.last = `${r.label} 로그인 시작`;
      } else if (kind === 'browser') {
        const receive = receiveOf(b);
        P.flow[r.id] = { kind: 'browser', loginId: str(b.login_id), receive, expiresAt: num(b.expires_at), state: receive === 'paste' ? 'awaiting_code' : 'awaiting_browser', errorCode: '', url, since: Date.now() };
        note(r.id, '', '');
        P.last = `${r.label} 로그인 시작`;
        pollLogin(r.id);
      } else if (kind === 'web') {   // 터미널 창 없는 웹 인증: 진행 상태는 서비스의 상태 확인으로만 본다
        P.flow[r.id] = { kind: 'web', intent: 'login', url, since: Date.now() };
        P.pollGiveUp = false;
        note(r.id, '', '');
        P.last = `${r.label} 로그인 시작`;
      } else if (kind === 'manual') {
        P.flow[r.id] = { kind: 'manual', command: str(b.command) };
        note(r.id, '터미널 창을 열지 못했습니다. 아래 명령을 터미널에 붙여 넣어 실행하세요.', 'warn');
      } else if (kind === 'not_installed') {   // 설치 안내 문구를 보인다. 설치한 뒤 같은 행의 `연결 확인` 으로 상태를 다시 읽는다
        note(r.id, INSTALL[r.id], 'warn');
        P.last = '로그인 시작 실패';
      } else {
        note(r.id, errLine(res), 'err');
        P.last = '로그인 시작 실패';
      }
      await load(true);
    });
  }

  function stopLoginPoll(id) { if (P.timers.login[id]) { clearTimeout(P.timers.login[id]); delete P.timers.login[id]; } }
  function pollLogin(id) {
    stopLoginPoll(id);
    const tick = async () => {
      delete P.timers.login[id];
      const f = P.flow[id];
      if (!f || f.kind !== 'browser' || !document.body.contains(P.root)) return;
      try {
        const res = await jget(`/api/providers/${encodeURIComponent(id)}/login/${encodeURIComponent(f.loginId)}`);
        if (res.ok && res.body) {
          f.state = str(res.body.state);
          f.errorCode = str(res.body.error_code);
          f.url = polledUrl(f.url, res.body);   // 인증 주소가 로그인 시작 뒤에 나오면 여기서 받는다
          if (f.state === 'succeeded') {
            delete P.flow[id];
            note(id, '로그인했습니다.', 'ok');
            P.last = '로그인 성공';
            await load(true);
            return;
          }
          if (['failed', 'cancelled', 'timeout'].includes(f.state)) { render(); await load(true); return; }
        } else if (res.status === 404) {
          delete P.flow[id];
          note(id, '진행 중인 로그인을 찾지 못했습니다. 다시 시도하세요.', 'warn');
          render();
          return;
        }
      } catch (_) { /* 다음 주기에 다시 */ }
      render(true);   // 상태가 바뀐 때만 다시 그린다(붙여넣는 중인 칸을 지우지 않는다)
      P.timers.login[id] = setTimeout(tick, POLL_LOGIN_MS);
    };
    P.timers.login[id] = setTimeout(tick, POLL_LOGIN_MS);
  }
  function flowLine(f) {
    if (f.state === 'awaiting_browser' && f.receive === 'acp') return '브라우저 창에서 Google 로그인을 마쳐 주세요. 끝나면 자동으로 이어집니다.';
    if (f.state === 'awaiting_browser') return '브라우저에서 로그인을 마치세요. 끝나면 자동으로 이어집니다.';
    if (f.state === 'awaiting_code') return '브라우저에서 승인한 뒤 표시되는 코드를 붙여 넣으세요.';
    if (f.state === 'exchanging') return '로그인을 마무리하는 중입니다.';
    if (f.state === 'cancelled') return '로그인을 취소했습니다.';
    if (f.state === 'timeout') return '로그인 시간이 지났습니다. 다시 시도하세요.';
    if (f.state === 'failed') return `로그인에 실패했습니다. ${(f.receive === 'acp' && LOGIN_ERR_ACP[f.errorCode]) || LOGIN_ERR[f.errorCode] || (f.errorCode ? `오류 코드: ${f.errorCode}` : '')}`.trim();
    return '';
  }
  const flowOpen = (f) => f && f.kind === 'browser' && ['awaiting_browser', 'awaiting_code', 'exchanging'].includes(f.state);

  async function sendCode(r) {
    const f = P.flow[r.id];
    const code = (P.code[r.id] || '').trim();
    if (!f || !code) return;
    await act(r, 'code', async () => {
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/login/${encodeURIComponent(f.loginId)}/code`, { code });
      P.code[r.id] = '';
      if (res.ok) { f.state = 'exchanging'; pollLogin(r.id); } else note(r.id, errLine(res), 'err');
    });
  }
  async function cancelLogin(r) {
    const f = P.flow[r.id];
    if (!f) return;
    await act(r, 'cancel', async () => {
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/login/${encodeURIComponent(f.loginId)}/cancel`, {});
      stopLoginPoll(r.id);
      P.code[r.id] = '';
      delete P.flow[r.id];
      note(r.id, res.ok ? '로그인을 취소했습니다.' : errLine(res), res.ok ? '' : 'err');
      P.last = '로그인 취소';
      await load(true);
    });
  }
  // `코드로 로그인`: 진행 중인 자동 로그인을 취소한 뒤 승인 코드 붙여 넣기 로그인을 시작한다
  async function codeLogin(r) {
    const f = P.flow[r.id];
    if (flowOpen(f)) {
      await act(r, 'cancel', async () => {
        await jpost(`/api/providers/${encodeURIComponent(r.id)}/login/${encodeURIComponent(f.loginId)}/cancel`, {});
        stopLoginPoll(r.id);
      });
    }
    delete P.flow[r.id];
    await login(r, 'code');
  }
  async function logout(r) {
    await act(r, 'logout', async () => {
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/logout`, {});
      const b = res.body || {};
      if (res.status === 202 && b.kind === 'terminal') {
        P.flow[r.id] = { kind: 'terminal', intent: 'logout', command: str(b.command), since: Date.now() };
        P.pollGiveUp = false;
        note(r.id, '터미널 창에서 로그아웃을 마친 뒤 `연결 확인`을 누르세요.', '');
      } else if (res.status === 501 && b.error === 'terminal_unavailable') {
        P.flow[r.id] = { kind: 'manual', command: str(b.command) };
        note(r.id, '터미널 창을 열지 못했습니다. 아래 명령을 터미널에 붙여 넣어 실행하세요.', 'warn');
      } else if (res.ok && b.kind === 'cli') {   // CLI 가 로그인을 소유하는 경로: 서비스가 창 없이 로그아웃 명령을 실행했다(토큰은 CLI 가 지웠다)
        note(r.id, '로그아웃했습니다.', 'ok');
        P.last = '로그아웃';
      } else if (res.ok) {
        note(r.id, b.deleted === false ? '보관한 로그인 정보가 없었습니다.' : `로그아웃했습니다. 보관한 로그인 정보를 지웠습니다.${b.revoked === false ? ' 서버 쪽 폐기는 확인하지 못했습니다.' : ''}`, 'ok');
        P.last = '로그아웃';
      } else {
        note(r.id, errLine(res, LOGOUT_ERR), 'err');
      }
      await load(true);
    });
  }
  async function copyCommand(r, text) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (_) { ok = false; }
    note(r.id, ok ? '명령을 복사했습니다.' : '복사하지 못했습니다. 명령을 직접 선택해 복사하세요.', ok ? 'ok' : 'warn');
    render();
  }
  function chooseModel(r, id) {
    P.pick[r.id] = id;
    const active = P.data.selection && P.data.selection.route === r.id;
    if (active && id !== (P.data.selection.model ?? null)) useRoute(r, id); else render();
  }
  function chooseEffort(r, id) {
    P.pickEffort[r.id] = id;
    const active = P.data.selection && P.data.selection.route === r.id;
    if (active && id !== (P.data.selection.effort ?? null)) useRoute(r, undefined, id); else render();
  }

  // ------------------------------------------------------------------ 경로 행과 메뉴
  // @pure-start rows  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM·전역 상태를 쓰지 않는다)
  // 로그인 정보가 있는 상태(만료됨 포함). `⋯` 메뉴의 재인증·연결 해제와 행의 `로그인` 버튼이 이 기준을 쓴다.
  const CONNECTED_STATES = ['logged_in', 'expiring', 'expired', 'rate_limited'];
  function isConnected(r) {
    return !!(r && r.status && CONNECTED_STATES.indexOf(r.status.state) >= 0);
  }
  // 연동이 끝난 상태: 로그인 정보가 있고 지금 쓸 수 있다(만료됨은 다시 로그인해야 하므로 뺀다). 이 상태의 경로만 질문에 쓸 경로로 고른다.
  // 서비스의 routes.LINKED_STATES 와 같은 집합이다(서비스가 카드의 selectable 을 이 규칙으로 계산한다).
  const LINKED_STATES = CONNECTED_STATES.filter((s) => s !== 'expired');
  function isLinked(r) {
    return !!(r && r.status && LINKED_STATES.indexOf(r.status.state) >= 0);
  }
  // 연동 전 상태별로 아직 고를 수 없는 이유(행의 상태 줄 아래에 보인다)
  const PICK_WHY = {
    not_installed: 'CLI 를 설치하고 `연결 확인` 을 누르면 질문에 쓸 수 있습니다.',
    version_unsupported: '지원하는 버전으로 업데이트하고 `연결 확인` 을 누르면 질문에 쓸 수 있습니다.',
    logged_out: '로그인하면 질문에 쓸 수 있습니다.',
    logging_in: '로그인을 마치면 질문에 쓸 수 있습니다.',
    expired: '다시 로그인하면 질문에 쓸 수 있습니다.',
    unknown: '`연결 확인` 으로 로그인을 확인하면 질문에 쓸 수 있습니다.',
  };
  // 질문에 쓸 경로 라디오를 켤 수 있는가와 꺼진 이유. 켜짐은 서비스가 준 selectable 하나만 본다(어댑터 있음, 차단 밖, 연동 상태).
  // 어댑터 없음·차단·정책 거부는 상태 줄과 안내 줄(gateLine)이 이미 이유를 말하므로 why 가 빈 문자열이다
  function pickState(r) {
    const st = (r && r.status && r.status.state) || '';
    if (!r || st === 'unavailable' || st === 'policy_blocked' || (r.gate && r.gate.passed === false)) return { enabled: false, why: '' };
    if (r.selectable === true) return { enabled: true, why: '' };
    if (isLinked(r)) return { enabled: false, why: '' };
    return { enabled: false, why: Object.prototype.hasOwnProperty.call(PICK_WHY, st) ? PICK_WHY[st] : '`연결 확인` 으로 연결을 확인하면 질문에 쓸 수 있습니다.' };
  }
  // 서비스가 로그아웃을 지원하지 않는 경로(501 not_implemented). 카드에 지원 여부 필드가 없어 FE 가 경로 id 로 안다.
  // 근거: wask/connect/agy_auth.py 의 logout() 은 늘 501 을 준다. agy 에는 로그아웃 하위 명령이 없고 대화형 안의 /logout 슬래시 명령뿐이다(docs/36e 4.3).
  // 와스크가 그 명령을 대신 실행할 수 있게 되면 이 목록에서 뺀다.
  const NO_LOGOUT = {
    'gemini.agy': 'Antigravity 는 와스크에서 로그아웃할 수 없습니다. agy 를 실행해 /logout 을 입력하세요.',
  };
  const noLogoutHint = (r) => (r && Object.prototype.hasOwnProperty.call(NO_LOGOUT, r.id) ? NO_LOGOUT[r.id] : '');
  // `⋯` 메뉴 항목: 재인증(로그인 호출)과 연결 해제(로그아웃 호출). 지금 쓰는 경로를 해제할 때만 확인(confirm)을 받는다.
  // 상태가 확인 안 됨(unknown, 상태 명령이 없는 agy)이면 로그인 정보가 있는지 모르므로 연결 해제를 막지 않는다(로그아웃 명령은 정보가 없어도 해롭지 않다)
  function menuModel(r, activeId, inFlow) {
    const st = r && r.status ? r.status.state : '';
    const gone = st === 'unavailable';
    const noLogin = gone || !!inFlow || st === 'not_installed' || st === 'version_unsupported' || st === 'policy_blocked' || st === 'logging_in';
    const connected = isConnected(r);
    const hint = noLogoutHint(r);
    return [
      { id: 'reauth', label: connected ? '재인증' : '로그인', danger: false, disabled: noLogin, confirm: false, hint: '' },
      { id: 'disconnect', label: '연결 해제', danger: true, disabled: gone || !!hint || !(connected || st === 'unknown'), confirm: !!r && r.id === activeId, hint },
    ];
  }
  // 응답으로 온 인증 주소는 https 만 링크로 쓴다(아이디·비밀번호가 붙은 주소와 너무 긴 주소도 버린다)
  function safeHttpsUrl(u) {
    if (typeof u !== 'string' || u.length > 2048) return '';
    let x;
    try { x = new URL(u); } catch (_) { return ''; }
    return x.protocol === 'https:' && !x.username && !x.password ? x.href : '';
  }
  // 목록 안 이동: 위·아래는 처음과 끝이 이어지고(순환) Home·End 는 양 끝. 그 밖의 키는 null
  function stepIndex(i, n, key) {
    if (!(n > 0)) return null;
    if (key === 'ArrowDown') return (i + 1) % n;
    if (key === 'ArrowUp') return (i - 1 + n) % n;
    if (key === 'Home') return 0;
    if (key === 'End') return n - 1;
    return null;
  }
  // Tab 순환: 맨 끝에서 Tab 은 처음으로, 맨 앞에서 Shift+Tab 은 끝으로
  function cycleIndex(i, n, shift) {
    if (!(n > 0)) return null;
    return shift ? (i <= 0 ? n - 1 : i - 1) : (i >= n - 1 ? 0 : i + 1);
  }
  // 메뉴에서 처음 포커스를 받을 항목의 위치(꺼진 항목은 건너뛴다). 없으면 -1
  function firstEnabled(items, busy) {
    if (busy) return -1;
    const list = Array.isArray(items) ? items : [];
    for (let i = 0; i < list.length; i++) if (!list[i].disabled) return i;
    return -1;
  }
  // 메뉴가 열려 있을 때 문서 클릭이 닫아야 하는가(안쪽 클릭은 닫지 않는다)
  function closesOnOutsideClick(open, insideOverlay) {
    return !!open && !insideOverlay;
  }
  // @pure-end rows
  // 시작 안내(docs/36e 5.2a): 연결된 모델이 하나도 없으면 3단계 안내 카드를 보인다. 사용자가 닫으면 숨고(`ui.closed`), `시작 안내 보기`(`ui.force`)로 다시 연다.
  // 구독 선택과 로그인만 말한다(모델 단계·추론 깊이는 개발 모드에서만 보이는 컨트롤이라 이 안내와 무관하다).
  // @pure-start onboard  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM·전역 상태를 쓰지 않는다. isLinked 는 rows 구간의 것)
  const ONBOARD_STEPS = ['사용할 구독을 고르세요.', '로그인하세요.', '연결이 확인되면 게임에서 질문하세요.'];
  // d = GET /api/providers 본문(없으면 보이지 않음), ui = { closed, force } -> { visible, linked, now(지금 할 단계 번호, 모두 끝나면 0), steps:[{n, text, done}] }
  function onboardModel(d, ui) {
    const routes = d && Array.isArray(d.routes) ? d.routes : [];
    const linked = routes.some((r) => isLinked(r));
    const done = [!!(d && d.selection && d.selection.route), linked, !!(d && d.ready === true)];
    const steps = ONBOARD_STEPS.map((text, i) => ({ n: i + 1, text, done: done[i] }));
    const next = steps.find((s) => !s.done);
    const u = ui || {};
    return { visible: !!d && (!!u.force || (!linked && !u.closed)), linked, now: next ? next.n : 0, steps };
  }
  // @pure-end onboard
  // @pure-start loginflow  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다)
  // 로그인 응답 -> 화면이 할 일. installable 은 설치 안내 문구가 있는 경로인가
  function classifyLogin(status, b, installable) {
    const body = b || {};
    if (status === 202 && body.kind === 'terminal') return 'terminal';
    if (status === 202 && body.kind === 'browser' && body.login_id) return 'browser';
    if (status === 202) return 'web';
    if (status === 501 && body.error === 'terminal_unavailable') return 'manual';
    if (body.error === 'not_installed' && installable) return 'not_installed';
    return 'error';
  }
  // 로그인 완료를 기다리다 시간이 지났을 때의 안내. 기다림이 아닌 흐름 종류는 빈 문자열
  function giveUpNote(kind) {
    if (kind === 'terminal') return '기다리는 시간이 지났습니다. 터미널에서 마친 뒤 `연결 확인`을 누르세요.';
    if (kind === 'web') return '기다리는 시간이 지났습니다. 다시 로그인하세요.';
    return '';
  }
  // 로그인 진행 응답(login_state)에 인증 주소가 나오면 받는다. https 만 쓰고, 없거나 안전하지 않으면 이전 값을 둔다
  function polledUrl(prev, body) {
    return safeHttpsUrl(body && body.url) || prev || '';
  }
  // 로그인 요청 본문: 보조 방식이 있으면 {mode}, 없으면 빈 객체(기본 로그인)
  function loginBody(mode) {
    return typeof mode === 'string' && mode ? { mode } : {};
  }
  // 로그인 응답의 받기 방식: paste(승인 코드 붙여 넣기) | acp(CLI 가 브라우저를 열고 끝을 받는다. 주소·코드 칸 없음) | loopback(그 밖)
  function receiveOf(b) {
    const v = b && b.receive;
    return v === 'paste' || v === 'acp' ? v : 'loopback';
  }
  // 보조 버튼 `코드로 로그인`을 보일 때: 자동 로그인(acp)이 기다리는 중이거나, 성공하지 못하고 끝났을 때
  function showCodeLogin(f) {
    return !!f && f.kind === 'browser' && f.receive === 'acp' && ['awaiting_browser', 'failed', 'timeout', 'cancelled'].includes(f.state);
  }
  // 공급사 로고 파일(경로의 provider 값 → dashboard/ 의 SVG). 모르는 값은 null 이라 글자 아이콘으로 그린다
  const LOGOS = { anthropic: 'logo-claude.svg', openai: 'logo-openai.svg', google: 'logo-gemini.svg' };
  function logoFor(provider) {
    return Object.prototype.hasOwnProperty.call(LOGOS, provider) ? LOGOS[provider] : null;
  }
  // @pure-end loginflow

  const activeId = () => (P.data && P.data.selection ? P.data.selection.route : null);
  const CHECK_COST = { 'gemini.agy': '연결 확인은 모델 호출 1회가 한도에서 차감됩니다.' };

  function badges(r) {
    return arr(r.badges).filter((b) => BADGE[b]).map((b) => h('span', { class: `pv-badge ${BADGE[b][1]}`, title: BADGE[b][2], text: BADGE[b][0] }));
  }
  function icon(r) {
    const file = logoFor(r.provider);
    const cls = `pv-ic pv-ic-${str(r.provider).replace(/[^a-z]/g, '')}`;
    if (!file) return h('span', { class: cls, 'aria-hidden': 'true', text: str(r.label).trim().charAt(0).toUpperCase() });
    return h('span', { class: `${cls} pv-ic-logo`, 'aria-hidden': 'true' }, h('img', { class: 'pv-ic-img', src: `/static/${file}`, alt: '', width: 20, height: 20 }));
  }
  // 단계가 가리키는 모델 이름(작은 글씨). 해석하지 못했거나 기본 단계면 서버가 준 이름(없으면 제공자 기본)만 보인다. 모델이 필수인 경로(unresolved)는 확인 전이라고 보인다.
  // 그 단계에서 실행 인자로 걸리는 깊이(resolved.effort)가 있으면 깊이 이름을 덧붙인다(예: 'GPT-6-Luna · 낮음').
  function resText(m, efforts) {
    const x = m && m.resolved;
    if (!x || typeof x !== 'object') return '';
    if (x.source === 'unresolved') return '확인 전';
    if (x.source === 'default' || x.source === 'fallback' || !x.model) return str(x.label) || '제공자 기본';
    const name = str(x.label) || str(x.model);
    const e = str(x.effort) ? arr(efforts).find((y) => y && y.id === x.effort) : null;
    return e ? `${name} · ${str(e.label) || x.effort}` : name;
  }
  // 고른 단계의 해석 상태 한 줄(모델을 못 찾았거나 목록이 낡았을 때만)
  function modelNote(r) {
    const cur = pickedModel(r);
    const m = arr(r.models).find((x) => x && x.id === cur);
    const x = m && m.resolved;
    if (!x || typeof x !== 'object') return '';
    const parts = [];
    if (x.source === 'fallback' && cur !== 'default') parts.push(`고른 단계의 모델을 확인하지 못해 ${str(x.label) ? `${str(x.label)}로` : '제공자 기본으로'} 실행됩니다.`);   // 서버가 준 이름은 '…깊이'처럼 받침 없이 끝난다
    if (x.source === 'unresolved') parts.push('고른 단계의 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 받으세요. 그 전에는 질문이 거부됩니다.');
    if (x.stale) parts.push('모델 목록을 새로 받지 못했습니다.');
    return parts.join(' ');
  }
  // 추론 깊이 한 줄(작은 글씨): 고른 깊이를 이 모델에서 걸 수 없으면 알려 준다
  function effortText(e) {
    const x = e && e.resolved;
    return x && x.source === 'fallback' && !e.default ? '적용 안 됨' : '';
  }
  function effortNote(r) {
    const cur = pickedEffort(r);
    const e = arr(r.efforts).find((x) => x && x.id === cur);
    const x = e && e.resolved;
    if (!x || typeof x !== 'object') return '';
    const parts = [];
    if (x.source === 'fallback' && !e.default) parts.push('고른 추론 깊이를 이 모델에서 쓸 수 없어 기본 깊이로 실행됩니다.');
    if (x.stale && x.source !== 'default') parts.push('모델 목록을 새로 받지 못했습니다.');
    return parts.join(' ');
  }
  // 개발 모드(대시보드 하단 줄의 UI 스위치, app.js 의 WaskDash.dev). 꺼짐(기본)이면 모델 단계·추론 깊이 선택 컨트롤을 그리지 않고 지금 적용되는 값만 읽기 전용으로 보인다.
  // 서비스 API 는 그대로다(화면 한정, 보안 경계가 아님).
  const devOn = () => !!(window.WaskDash.dev && window.WaskDash.dev.isOn());
  // 지금 적용되는 모델·깊이 한 줄(예: '예시 모델 (light) · 낮음'). 단계가 가리키는 모델 이름과 깊이는 서버가 푼 값(resolved)을 쓰고, 없으면 단계 이름과 고른 깊이 이름.
  function appliedText(r) {
    const m = arr(r.models).find((x) => x && x.id === pickedModel(r));
    let txt = m ? (resText(m, r.efforts) || str(m.label)) : '';
    const efforts = arr(r.efforts);
    const e = efforts.length > 1 ? efforts.find((x) => x && x.id === pickedEffort(r)) : null;
    if (e && !e.default && str(e.label) && !txt.includes(str(e.label))) txt = txt ? `${txt} · ${str(e.label)}` : str(e.label);
    return txt;
  }
  function appliedRow(r) {
    const txt = appliedText(r);
    if (!txt) return null;
    return h('span', { class: 'pv-models pv-model-one pv-applied', title: '현재 적용되는 모델과 추론 깊이입니다. 모델 단계는 게임 안 와스크 창에서도 고를 수 있고, 추론 깊이는 하단의 개발 모드를 켜서 바꿉니다.', 'data-applied': r.id },
      h('span', { class: 'pv-model-cap', text: '적용' }), h('span', { text: txt }));
  }
  function effortRow(r) {
    if (!devOn()) return null;
    const efforts = arr(r.efforts);
    if (efforts.length < 2) return null;
    const cur = pickedEffort(r);
    const name = `pv-effort-${r.id}`;
    const disabled = !!P.busy[r.id] || isUnavailable(r);
    return h('div', { class: 'pv-models pv-efforts', role: 'radiogroup', 'aria-label': `${r.label} 추론 깊이` },
      h('span', { class: 'pv-model-cap', text: '추론 깊이' }),
      efforts.map((e, i) => {
        const id = `${name}-${i}`;
        return h('label', { class: 'pv-model', for: id },
          h('input', { type: 'radio', id, name, value: String(i), checked: e.id === cur, disabled, 'data-fk': `effort:${r.id}:${i}`, on: { change: () => chooseEffort(r, e.id) } }),
          h('span', { text: e.label }),
          effortText(e) ? h('span', { class: 'pv-model-res', text: effortText(e) }) : null);
      }));
  }
  function modelRow(r) {
    const models = arr(r.models);
    if (!models.length) return null;
    if (!devOn()) return appliedRow(r);
    const cur = pickedModel(r);
    if (models.length === 1) return h('span', { class: 'pv-models pv-model-one', title: '모델' }, models[0].label);
    const name = `pv-model-${r.id}`;
    const disabled = !!P.busy[r.id] || isUnavailable(r);   // 어댑터가 없는 경로는 모델도 고를 수 없다
    return h('div', { class: 'pv-models', role: 'radiogroup', 'aria-label': `${r.label} 모델` },
      models.map((m, i) => {
        const id = `${name}-${i}`;
        return h('label', { class: 'pv-model', for: id },
          h('input', { type: 'radio', id, name, value: String(i), checked: m.id === cur, disabled, 'data-fk': `model:${r.id}:${i}`, on: { change: () => chooseModel(r, m.id) } }),
          h('span', { text: m.label }),
          resText(m, r.efforts) ? h('span', { class: 'pv-model-res', text: resText(m, r.efforts), title: m.resolved && m.resolved.model ? str(m.resolved.model) : '' }) : null);
      }));
  }
  function gateLine(r) {
    const g = r.gate || {};
    if (isUnavailable(r)) return '';   // 상태 줄이 이미 이유를 말한다
    if (g.passed === false) return API_ERR[g.reason] || '이 경로는 지금 고를 수 없습니다.';   // 연동 전 이유는 pickState 의 why 가 말한다
    return '';
  }
  function urlHint(r, f) {
    if (!f || !f.url) return null;
    const link = h('a', { href: f.url, target: '_blank', rel: 'noopener noreferrer', 'data-fk': `url:${r.id}`, text: '이 주소' });
    if (f.receive === 'paste') return f.state !== 'awaiting_code' ? null : h('p', { class: 'pv-flow-url' }, link, '를 열어 로그인하고, 마지막 화면의 승인 코드를 복사해 아래 칸에 붙여 넣으세요.');   // CLI 가 브라우저를 열지 않는 경로
    return h('p', { class: 'pv-flow-url' }, '브라우저가 열리지 않으면 ', link, '를 여세요.');
  }
  // 수동 로그인 안내를 보일 때: 붙여 넣기 흐름이 주소 없이 기다리거나, 실패·시간 초과로 끝났을 때
  function manualHint(r, f) {
    const text = MANUAL_LOGIN[r.id];
    if (!text || !f || f.kind !== 'browser') return null;
    const show = ['failed', 'timeout'].includes(f.state) || (f.receive === 'paste' && f.state === 'awaiting_code' && !f.url);
    return show ? h('p', { class: 'pv-flow-sub muted', 'data-fk': `manual:${r.id}` }, rich(text)) : null;
  }
  function flowBox(r) {
    const f = P.flow[r.id];
    if (!f) return null;
    const busy = !!P.busy[r.id];
    const dismiss = h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '닫기', disabled: busy, 'data-fk': `close:${r.id}`, on: { click: () => { delete P.flow[r.id]; note(r.id, ''); render(); } } });
    if (f.kind === 'terminal' || f.kind === 'manual') {
      return h('div', { class: 'pv-flow' },
        f.command ? h('p', { class: 'pv-cmd' }, h('code', { text: f.command }), h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '명령 복사', 'data-fk': `copy:${r.id}`, on: { click: () => copyCommand(r, f.command) } })) : null,
        urlHint(r, f),
        h('div', { class: 'pv-flow-actions' }, dismiss));
    }
    if (f.kind === 'web') {   // 서비스가 CLI 의 웹 인증을 직접 열고 상태만 읽는다(터미널 창 없음)
      return h('div', { class: 'pv-flow' },
        h('p', { class: 'pv-flow-line', text: '브라우저에서 로그인을 마치면 자동으로 이어집니다.' }),
        urlHint(r, f),
        h('div', { class: 'pv-flow-actions' }, dismiss));
    }
    const line = flowLine(f);
    const open = flowOpen(f);
    return h('div', { class: 'pv-flow' },
      h('p', { class: 'pv-flow-line' }, rich(line)),
      f.expiresAt ? h('p', { class: 'muted pv-flow-sub', text: `제한 시간 ${fmtClock(f.expiresAt)} 까지` }) : null,
      urlHint(r, f),
      open && f.receive === 'acp' ? h('p', { class: 'pv-flow-sub muted' }, rich('브라우저 창이 열리지 않으면 `코드로 로그인`을 누르세요. 주소를 직접 열고 승인 코드를 붙여 넣는 방식입니다.')) : null,
      manualHint(r, f),
      open && f.receive === 'paste' && f.state === 'awaiting_code' ? h('div', { class: 'pv-code' },
        h('label', { class: 'pv-k', for: `pv-code-${r.id}`, text: '승인 코드' }),
        h('input', { type: 'password', id: `pv-code-${r.id}`, class: 'pv-code-input', autocomplete: 'off', spellcheck: 'false', maxlength: '1024', value: P.code[r.id] || '', 'data-fk': `code:${r.id}`,
          on: { input: (e) => { P.code[r.id] = e.target.value; const b = document.getElementById(`pv-send-${r.id}`); if (b) b.disabled = !e.target.value.trim() || busy; }, keydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); sendCode(r); } } } }),
        h('button', { type: 'button', id: `pv-send-${r.id}`, class: 'btn btn-sm', text: '코드 보내기', disabled: busy || !(P.code[r.id] || '').trim(), 'data-fk': `send:${r.id}`, on: { click: () => sendCode(r) } })) : null,
      h('div', { class: 'pv-flow-actions' },
        open ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '취소', disabled: busy, 'data-fk': `cancel:${r.id}`, on: { click: () => cancelLogin(r) } }) : null,
        !open ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '다시 시도', disabled: busy, 'data-fk': `retry:${r.id}`, on: { click: () => { const m = f.receive === 'paste' ? 'code' : undefined; delete P.flow[r.id]; login(r, m); } } }) : null,
        showCodeLogin(f) ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '코드로 로그인', disabled: busy, 'data-fk': `codelogin:${r.id}`, on: { click: () => codeLogin(r) } }) : null,
        !open ? dismiss : null));
  }
  function installBox(r) {
    const st = r.status && r.status.state;
    if (st !== 'not_installed' || !INSTALL[r.id]) return null;
    const open = !!P.install[r.id];
    return h('div', { class: 'pv-install' },
      r.id === FETCH_ROUTE ? fetchBox(r) : null,
      h('div', { class: 'pv-install-btns' },
        h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: open ? '설치 안내 닫기' : '설치 안내', 'aria-expanded': String(!!open), 'data-fk': `install:${r.id}`, on: { click: () => { P.install = { ...P.install, [r.id]: !open }; render(); } } })),
      open ? h('p', { class: 'pv-install-text' }, rich(INSTALL[r.id])) : null);
  }
  // ----- 공식 Claude Code 받기(docs/36g 5.3). claude.cli 가 설치 안 됨일 때만 보인다. 동의 → 진행률 → 완료(상태를 다시 읽어 `로그인` 버튼이 켜진다)
  const FETCH_ROUTE = 'claude.cli';
  const FETCH_BASE = '/api/providers/claude.cli/install';
  const FETCH_POLL_MS = 700;
  const FETCH_ERR = {
    consent_required: '안내에 동의해야 받을 수 있습니다.',
    install_in_progress: '이미 받는 중입니다.',
    already_installed: '이 PC 에 쓸 수 있는 Claude Code 가 이미 있습니다. `연결 확인`을 누르세요.',
    version_mismatch: '받을 버전이 바뀌었습니다. 화면을 다시 읽은 뒤 다시 누르세요.',
    unsupported_platform: '이 운영체제에서는 공식 Claude Code 받기를 지원하지 않습니다. 직접 설치하세요.',
  };
  const mb = (n) => `${Math.round((num(n) || 0) / 1048576)} MB`;
  async function loadFetchInfo() {
    const r = routeById(FETCH_ROUTE);
    const need = (r && r.status && r.status.state === 'not_installed') || (P.fetch.job && ['running', 'verifying'].includes(P.fetch.job.state));
    if (!need) return;
    try {
      const res = await jget(FETCH_BASE);
      if (!res.ok || !res.body) { P.fetch.info = null; return; }
      P.fetch.info = res.body;
      const j = res.body.job;   // 다른 창에서 시작한 받기도 이어서 보인다
      if (j && (!P.fetch.job || P.fetch.job.id === j.id)) { P.fetch.job = j; if (['running', 'verifying'].includes(j.state)) pollFetch(); }
    } catch (_) { P.fetch.info = null; }
  }
  function consentDialog(info) {
    return openDialog((dlg, close) => {
      const box = h('input', { type: 'checkbox', id: 'pv-fetch-box' });
      const go = h('button', { type: 'button', class: 'btn', disabled: true, text: '동의하고 받기', on: { click: () => close(true) } });
      box.addEventListener('change', () => { go.disabled = !box.checked; });
      dlg.setAttribute('aria-labelledby', 'pv-dlg-title');
      dlg.appendChild(h('div', { class: 'pv-dlg-body' },
        h('h3', { id: 'pv-dlg-title', class: 'pv-dlg-title', text: '공식 Claude Code 받기' }),
        h('p', { class: 'pv-dlg-text', text: `Anthropic 의 공식 Claude Code(버전 ${str(info.version)}, 약 ${mb(info.size)})를 Anthropic 배포 서버(downloads.claude.ai)에서 이 PC 로 직접 받습니다. 와스크는 이 프로그램을 재배포하지 않으며, 받은 파일은 크기와 해시가 공식 값과 같을 때만 씁니다.` }),
        h('p', { class: 'pv-dlg-text', text: 'Claude Code 는 Anthropic 의 소프트웨어이고, 사용에는 Anthropic 의 약관이 적용됩니다. 로그인은 Anthropic 의 공식 로그인 화면에서 본인 구독 계정으로 합니다. 이미 직접 설치한 Claude Code 가 있으면 그것을 먼저 씁니다.' }),
        h('label', { class: 'pv-ack', for: 'pv-fetch-box' }, box, h('span', { text: '위 내용을 읽었고 Anthropic 에서 직접 받는 데 동의합니다.' })),
        h('div', { class: 'pv-dlg-actions' }, go, h('button', { type: 'button', class: 'btn btn-ghost', text: '취소', on: { click: () => close(false) } }))));
      setTimeout(() => box.focus(), 0);
    });
  }
  async function startFetch(r) {
    const info = P.fetch.info;
    if (!info || !info.supported) return;
    if (!(await consentDialog(info))) return;
    await act(r, 'fetch', async () => {
      const res = await jpost(FETCH_BASE, { consent: true, version: str(info.version) });
      if (res.ok && res.body) {
        P.fetch.job = res.body;
        note(r.id, '', '');
        P.last = '공식 Claude Code 받기 시작';
        pollFetch();
      } else note(r.id, errLine(res, FETCH_ERR), 'err');
    });
  }
  function stopFetchPoll() { if (P.fetch.timer) { clearTimeout(P.fetch.timer); P.fetch.timer = null; } }
  function pollFetch() {
    stopFetchPoll();
    P.fetch.timer = setTimeout(async () => {
      P.fetch.timer = null;
      const j = P.fetch.job;
      if (!j || !document.body.contains(P.root)) return;
      try {
        const res = await jget(`${FETCH_BASE}/${encodeURIComponent(j.id)}`);
        if (res.ok && res.body) P.fetch.job = res.body;
        else if (res.status === 404) { P.fetch.job = null; render(); return; }
      } catch (_) { /* 다음 주기에 다시 */ }
      const st = P.fetch.job && P.fetch.job.state;
      if (st === 'done') {
        note(FETCH_ROUTE, '받기를 마쳤습니다. `로그인`을 눌러 본인 구독 계정으로 로그인하세요.', 'ok');
        P.last = '공식 Claude Code 받기 완료';
        P.fetch.job = null;
        await load(true);
        return;
      }
      if (st === 'running' || st === 'verifying') { render(true); pollFetch(); return; }
      render();
    }, FETCH_POLL_MS);
  }
  async function cancelFetch(r) {
    const j = P.fetch.job;
    if (!j) return;
    await act(r, 'fetch_cancel', async () => {
      const res = await jpost(`${FETCH_BASE}/${encodeURIComponent(j.id)}/cancel`, {});
      if (!res.ok) note(r.id, errLine(res, FETCH_ERR), 'err');
    });
  }
  // @pure-start fetchview  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다)
  // 받기 상태 -> 화면 모양. info 가 없거나 지원하지 않으면 null(버튼을 그리지 않는다)
  function fetchView(info, job) {
    if (job && (job.state === 'running' || job.state === 'verifying')) {
      const total = Number(job.total) || 0;
      const got = Math.min(Number(job.received) || 0, total);
      const pct = total ? Math.floor((got * 100) / total) : 0;
      return { kind: 'progress', pct, text: job.state === 'verifying' ? '받은 파일을 검증하는 중입니다…' : `받는 중 ${pct}%` };
    }
    if (!info || !info.supported) return null;
    if (job && job.state === 'failed') return { kind: 'failed', text: String(job.message || '받기에 실패했습니다.'), button: '다시 받기' };
    if (job && job.state === 'cancelled') return { kind: 'idle', text: '받기를 취소했습니다.', button: '공식 Claude Code 받기' };
    return { kind: 'idle', text: '', button: '공식 Claude Code 받기' };
  }
  // @pure-end fetchview
  function fetchBox(r) {
    const v = fetchView(P.fetch.info, P.fetch.job);
    if (!v) return null;
    if (v.kind === 'progress') {
      const j = P.fetch.job;
      return h('div', { class: 'pv-fetch' },
        h('progress', { class: 'pv-fetch-bar', max: '100', value: String(v.pct), 'aria-label': '공식 Claude Code 받기 진행률' }),
        h('p', { class: 'pv-fetch-text', role: 'status', text: `${v.text} · ${mb(j.received)} / ${mb(j.total)}` }),
        h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '받기 취소', disabled: !!P.busy[r.id] || j.state !== 'running', 'data-fk': `fetch-cancel:${r.id}`, on: { click: () => cancelFetch(r) } }));
    }
    return h('div', { class: 'pv-fetch' },
      h('button', { type: 'button', class: 'btn btn-sm', text: v.button, disabled: !!P.busy[r.id], 'data-fk': `fetch:${r.id}`, on: { click: () => startFetch(r) } }),
      h('p', { class: `pv-fetch-text${v.kind === 'failed' ? ' pv-fetch-err' : ''}`, text: v.text || `Anthropic 에서 공식 프로그램(약 ${mb(P.fetch.info.size)})을 직접 받아 씁니다. 직접 설치하지 않아도 됩니다.` }));
  }
  function noticeButton(r) {
    if (!r.notice) return null;
    const key = `${r.notice.group}.${r.notice.key}`;
    return h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: r.notice.group === 'notice' ? '위험 안내 보기' : '전송 안내 보기', 'data-fk': `notice:${r.id}`, on: { click: () => showNotices(key) } });
  }

  // ----- 동작: 재인증(로그인 호출), 연결 해제(로그아웃 호출)
  function confirmDisconnect(r) {
    return openDialog((dlg, close) => {
      dlg.setAttribute('aria-labelledby', 'pv-dlg-title');
      const cancel = h('button', { type: 'button', class: 'btn btn-ghost', text: '취소', on: { click: () => close(false) } });
      dlg.appendChild(h('div', { class: 'pv-dlg-body' },
        h('h3', { id: 'pv-dlg-title', class: 'pv-dlg-title', text: `${r.label} 연결을 해제할까요?` }),
        h('p', { class: 'pv-dlg-text', text: '지금 질문에 쓰는 경로입니다. 해제하면 다른 경로를 고르거나 다시 연결하기 전까지 질문에 답하지 못합니다.' }),
        h('div', { class: 'pv-dlg-actions' }, h('button', { type: 'button', class: 'btn btn-ghost pv-danger', text: '연결 해제', on: { click: () => close(true) } }), cancel)));
      setTimeout(() => cancel.focus(), 0);
    });
  }
  async function disconnect(r) {
    const item = menuModel(r, activeId(), false)[1];
    if (item.disabled) return;
    if (item.confirm && !(await confirmDisconnect(r))) return;
    await logout(r);
  }
  const MENU_ACTIONS = { reauth: (r) => login(r), disconnect: (r) => disconnect(r) };

  function closeOverlays(focusKey) {
    if (!P.menu) return;
    P.menu = null;
    if (focusKey) P.forceFk = focusKey;
    render();
  }
  const menuItems = (r) => menuModel(r, activeId(), flowOpen(P.flow[r.id]) || !!(r.login && r.login.in_progress && r.login.kind === 'browser'));
  function openMenu(r) {
    P.menu = r.id;
    const first = firstEnabled(menuItems(r), !!P.busy[r.id]);   // 첫 항목이 꺼져 있으면 첫 활성 항목으로, 활성 항목이 없으면 `⋯` 에 둔다
    P.forceFk = first >= 0 ? `mi:${r.id}:${first}` : `menu:${r.id}`;
    render();
  }
  function pickMenu(r, item) {
    closeOverlays(`menu:${r.id}`);
    return MENU_ACTIONS[item.id](r);
  }
  // 열린 메뉴 안의 키 조작. list 는 지금 포커스를 받을 수 있는 요소들(순서대로)
  function overlayKeys(e, list, closeKey) {
    const i = list.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.preventDefault(); closeOverlays(closeKey); return; }
    if (e.key === 'Tab') {
      const j = cycleIndex(i, list.length, e.shiftKey);
      if (j !== null) { e.preventDefault(); list[j].focus(); }
      return;
    }
    const j = stepIndex(i, list.length, e.key);
    if (j !== null) { e.preventDefault(); list[j].focus(); }
  }
  function menuEl(r) {
    const open = P.menu === r.id;
    const items = menuItems(r);
    const btn = h('button', { type: 'button', class: 'pv-more', 'aria-label': `${r.label} 더 보기`, 'aria-haspopup': 'menu', 'aria-expanded': String(open), 'data-fk': `menu:${r.id}`,
      text: '⋯', on: {
        click: () => { if (open) closeOverlays(`menu:${r.id}`); else openMenu(r); },
        keydown: (e) => { if (e.key === 'ArrowDown' && !open) { e.preventDefault(); openMenu(r); } else if (e.key === 'Escape' && open) { e.preventDefault(); closeOverlays(`menu:${r.id}`); } },
      } });
    const wrap = h('div', { class: 'pv-menu' }, btn);
    if (!open) return wrap;
    const pop = h('div', { class: 'pv-pop pv-menu-pop', role: 'menu', 'aria-label': `${r.label} 동작` },
      items.map((it, i) => [h('button', { type: 'button', role: 'menuitem', class: `pv-mi${it.danger ? ' pv-mi-danger' : ''}`, disabled: it.disabled || !!P.busy[r.id], 'data-fk': `mi:${r.id}:${i}`,
        'aria-describedby': it.hint ? `pv-mi-note-${r.id}-${i}` : null, on: { click: () => pickMenu(r, it) } },
        h('span', { class: 'pv-mi-ic', 'aria-hidden': 'true', text: it.id === 'reauth' ? '↻' : '⊘' }), h('span', { text: it.label })),
        it.hint ? h('p', { class: 'pv-mi-note', id: `pv-mi-note-${r.id}-${i}`, text: it.hint }) : null]));
    pop.addEventListener('keydown', (e) => overlayKeys(e, Array.from(pop.querySelectorAll('button:not(:disabled)')), `menu:${r.id}`));
    wrap.appendChild(pop);
    return wrap;
  }

  // ----- 행
  // 질문에 쓸 경로 라디오. 모든 행이 한 묶음(name)이라 방향키로 켜진 경로 사이를 옮기며 고른다. 연동 전 경로는 꺼지고 이유가 행에 보인다.
  // 이미 고른 경로를 다시 누르는 것도 받는다(click): 안내 문안이 바뀌어 다시 확인이 필요하면 이 라디오가 그 길이다
  function useRadio(r, active) {
    const ps = pickState(r);
    const needAck = !!(r.notice && !r.notice.acked);
    const same = active && !needAck && (P.data.selection.model ?? null) === pickedModel(r) && (pickedEffort(r) === null || (P.data.selection.effort ?? null) === pickedEffort(r));
    const described = [`pv-st-${r.id}`, ps.why ? `pv-why-${r.id}` : null, gateLine(r) ? `pv-gate-${r.id}` : null].filter(Boolean).join(' ');
    return h('input', { type: 'radio', class: 'pv-use', name: 'pv-route', value: r.id, checked: active, 'aria-label': `${r.label} 질문에 사용`, 'aria-describedby': described,
      disabled: !!P.busy[r.id] || !ps.enabled,
      title: active ? '지금 질문에 쓰는 경로입니다' : (isUnavailable(r) ? '이 빌드에서는 쓸 수 없는 경로입니다' : (ps.enabled ? '이 경로를 질문에 사용' : (ps.why || gateLine(r) || '지금 고를 수 없는 경로입니다'))),
      'data-fk': `use:${r.id}`, on: { click: () => { if (!same) useRoute(r); } } });
  }
  // 연동 전 경로의 `로그인` 버튼(만료됨이면 `재인증`). 이름과 켜짐은 `⋯` 메뉴의 첫 항목과 같은 판정을 쓰고, 로그인할 수 없는 상태(설치 안 됨, 어댑터 없음, 진행 중)에서는 보이지 않는다
  function loginButton(r) {
    if (isLinked(r)) return null;
    const it = menuItems(r)[0];
    if (it.disabled) return null;
    return h('button', { type: 'button', class: 'btn btn-sm', text: it.label, disabled: !!P.busy[r.id], 'data-fk': `login:${r.id}`, on: { click: () => login(r) } });
  }
  // 구독 사용량 블록(usage.js 의 window.WaskUsage). 사용량을 모르는 서비스(404)나 usage.js 가 없으면 아무것도 그리지 않는다
  function usageBlock(r) {
    const U = window.WaskUsage;
    const v = U && P.usage ? U.pick(r.id) : null;
    return v ? U.blockEl(v) : null;
  }
  function row(r) {
    const active = activeId() === r.id;
    const n = P.notes[r.id];
    const gl = gateLine(r);
    const [stext, skind] = stateText(r);
    const f = P.flow[r.id];
    const st = (r.status && r.status.state) || 'unknown';
    const connectable = r.auth !== 'oauth_pkce';   // CLI 가 로그인을 소유하는 경로는 `연결 확인` 이 있다
    const why = pickState(r).why;
    return h('li', { class: `pv-row${active ? ' pv-active' : ''}${isUnavailable(r) ? ' pv-unavail' : ''}`, 'data-route': r.id, 'aria-label': r.label },
      h('div', { class: 'pv-row-main' },
        useRadio(r, active),
        icon(r),
        h('div', { class: 'pv-id' },
          h('p', { class: 'pv-name' }, h('span', { class: 'pv-title', text: r.label }), h('span', { class: 'pv-badges' }, badges(r))),
          h('p', { class: `pv-sub pv-st-${skind}`, id: `pv-st-${r.id}` }, h('span', { text: stext }), (f && (f.kind === 'terminal' || f.kind === 'web') && st !== 'logging_in') ? h('span', { class: 'pv-wait', text: f.intent === 'logout' ? '로그아웃 대기 중' : '로그인 대기 중' }) : null),
          why ? h('p', { class: 'pv-why', id: `pv-why-${r.id}` }, rich(why)) : null,
          DESC[r.id] ? h('p', { class: 'pv-desc', text: DESC[r.id] }) : null,
          CHECK_COST[r.id] && connectable ? h('p', { class: 'pv-cost', text: CHECK_COST[r.id] }) : null,
          gl ? h('p', { class: 'pv-gate', id: `pv-gate-${r.id}`, text: gl }) : null,
          modelNote(r) ? h('p', { class: 'pv-env', text: modelNote(r) }) : null,
          effortNote(r) ? h('p', { class: 'pv-env', text: effortNote(r) }) : null,
          arr(r.status && r.status.env_keys).length ? h('p', { class: 'pv-env' }, rich(`환경 변수 ${arr(r.status.env_keys).map((k) => `\`${str(k)}\``).join(', ')} 가 있어 실행 때 뺍니다.`)) : null,
          P.data.tiers_ignored && active ? h('p', { class: 'pv-gate', text: '고급 설정의 tier 별 지정은 아직 반영하지 않습니다.' }) : null),
        h('div', { class: 'pv-ctl' },
          modelRow(r),
          effortRow(r),
          noticeButton(r),
          loginButton(r),
          connectable ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: r.id === 'gemini.agy' ? '연결 확인(호출 1회)' : '연결 확인', disabled: !!P.busy[r.id] || isUnavailable(r), 'data-fk': `check:${r.id}`, on: { click: () => check(r) } }) : null,
          menuEl(r))),
      usageBlock(r),
      installBox(r),
      flowBox(r),
      h('p', { class: `pv-note${n && n.kind ? ` pv-note-${n.kind}` : ''}`, role: 'status', 'aria-live': 'polite' }, n ? rich(n.text) : (P.busy[r.id] ? '처리 중…' : '')));
  }

  // ------------------------------------------------------------------ 띠와 바닥줄
  function backHref() {
    const b = P.back && /^[a-z]+$/.test(P.back) ? P.back : '';
    return b ? `?view=${b}` : location.pathname;
  }
  function later() {
    try { sessionStorage.setItem(SETUP_LATER_KEY, String(P.data ? P.data.rev : '')); } catch (_) { /* 저장 못 하면 다음 열기에서 다시 안내한다 */ }
    location.href = backHref();
  }
  function guideClosed() {
    try { return sessionStorage.getItem(GUIDE_CLOSED_KEY) === '1'; } catch (_) { return false; }
  }
  function closeGuide() {
    try { sessionStorage.setItem(GUIDE_CLOSED_KEY, '1'); } catch (_) { /* 저장 못 하면 이번 화면에서만 닫힌다 */ }
    P.guideForce = false;
    P.guideShut = true;
    P.forceFk = 'guide-open';
    render();
  }
  function openGuide() {
    try { sessionStorage.removeItem(GUIDE_CLOSED_KEY); } catch (_) { /* 저장소가 없으면 이번 화면에서만 */ }
    P.guideForce = true;
    P.guideShut = false;
    P.forceFk = 'guide-close';
    render();
  }
  function guideEl(m) {
    return h('section', { class: 'pv-guide', 'aria-labelledby': 'pv-guide-title' },
      h('div', { class: 'pv-guide-head' },
        h('h3', { class: 'pv-guide-title', id: 'pv-guide-title', text: '시작 안내' }),
        h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '닫기', 'data-fk': 'guide-close', title: '안내를 닫습니다. 위쪽 `시작 안내 보기` 로 다시 엽니다.', on: { click: closeGuide } })),
      h('ol', { class: 'pv-guide-steps' }, m.steps.map((s) =>
        h('li', { class: `pv-guide-step${s.done ? ' pv-done' : ''}${s.n === m.now ? ' pv-now' : ''}`, 'aria-current': s.n === m.now ? 'step' : null },
          h('span', { class: 'pv-guide-mark', 'aria-hidden': 'true', text: s.done ? '✓' : String(s.n) }),
          h('span', { class: 'pv-guide-text', text: s.done ? `${s.text} (완료)` : s.text })))),
      h('p', { class: 'pv-guide-note' }, rich('아래 목록에서 구독 줄의 `로그인` 버튼으로 로그인하고, 로그인이 끝난 구독의 라디오를 눌러 질문에 쓸 경로로 고릅니다.')));
  }
  function bannerEl() {
    const d = P.data;
    const children = [];
    if (d) {
      const ready = d.ready === true;
      if (P.fromSetup && ready) {
        children.push(h('div', { class: 'pv-banner pv-banner-ok', role: 'status' },
          h('p', { class: 'pv-banner-text', text: '준비됐습니다. 이제 질문에 이 경로를 씁니다.' }),
          h('button', { type: 'button', class: 'btn', text: '대시보드로', 'data-fk': 'dash', on: { click: () => { location.href = backHref(); } } })));
      } else if (!ready) {
        children.push(h('div', { class: 'pv-banner pv-banner-warn', role: 'status' },
          h('p', { class: 'pv-banner-text', text: P.fromSetup ? '처음 쓰기 전에 모델을 고르고 로그인하세요.' : (REASON[d.setup && d.setup.reason] || '모델을 고르고 로그인하세요.') }),
          P.fromSetup ? h('button', { type: 'button', class: 'btn btn-ghost', text: '나중에', 'data-fk': 'later', title: '이번 세션에는 다시 안내하지 않습니다', on: { click: later } }) : null));
      }
    }
    const gm = onboardModel(d, { closed: P.guideShut || guideClosed(), force: P.guideForce });
    if (gm.visible) children.push(guideEl(gm));
    children.push(h('p', { class: 'pv-lead' }, '질문과 맥락은 고른 회사로 전송됩니다. ',
      h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '전송 내용 보기', 'data-fk': 'transfer', on: { click: () => showNotices(null) } }),
      gm.visible ? null : h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '시작 안내 보기', 'data-fk': 'guide-open', on: { click: openGuide } })));
    return children;
  }
  function footEl() {
    const d = P.data;
    if (!d) return [];
    return [`저장됨 · rev ${num(d.rev) === null ? '-' : d.rev}`, P.last ? ` · 마지막 기록: ${P.last}` : ''].join('');
  }

  // ------------------------------------------------------------------ 그리기
  function render(quiet) {
    if (!P.root) return;
    const sig = JSON.stringify([devOn(), P.data, P.loadErr, P.loading, P.notes, P.flow, P.busy, P.menu, P.pick, P.pickEffort, P.last, P.install, P.fromSetup, P.guideForce, P.guideShut, P.fetch.info, P.fetch.job, P.usage && [P.usage.routes, Math.floor((P.usage.now || 0) / 60)]]);
    if (quiet && sig === P.sig) return;
    P.sig = sig;
    const ae = document.activeElement;
    const live = ae && ae.getAttribute && P.root.contains(ae) ? ae.getAttribute('data-fk') : null;
    const fk = P.forceFk || live || P.pendingFk;
    P.forceFk = null;
    const caret = live && typeof ae.selectionStart === 'number' ? ae.selectionStart : null;
    P.rendering = true;
    P.banner.textContent = '';
    P.grid.textContent = '';
    if (P.loading) {
      P.grid.appendChild(h('p', { class: 'empty', text: '모델 선택 정보를 읽는 중입니다…' }));
    } else if (P.loadErr && !P.data) {
      P.grid.appendChild(h('p', { class: 'empty', role: 'alert', text: P.loadErr }));
      P.grid.appendChild(h('button', { type: 'button', class: 'btn', text: '다시 읽기', 'data-fk': 'reload', on: { click: () => load() } }));
    } else {
      for (const el of bannerEl()) P.banner.appendChild(el);
      if (P.loadErr) P.banner.appendChild(h('p', { class: 'pv-banner pv-banner-warn', role: 'alert', text: P.loadErr }));
      const rows = arr(P.data && P.data.routes);   // 모든 경로가 처음부터 행이다(서비스가 주는 순서 그대로)
      P.grid.appendChild(h('h3', { class: 'pv-sec', text: '구독 경로' }));
      P.grid.appendChild(rows.length
        ? h('ul', { class: 'pv-list', 'aria-label': '구독 경로' }, rows.map((r) => row(r)))
        : h('p', { class: 'empty pv-empty', text: '표시할 경로가 없습니다. 서비스가 경로 목록을 주지 않았습니다.' }));
    }
    P.foot.textContent = footEl();
    if (fk) {
      const find = (k) => P.root.querySelector(`[data-fk="${k.replace(/"/g, '')}"]`);
      let el = find(fk);
      if (!el || el.disabled) {   // 눌러서 잠기거나 사라진 버튼이면(예: 로그인을 시작해 숨은 `로그인`) 같은 행의 `⋯` 로 포커스를 옮긴다
        const route = fk.split(':')[1];
        if (route && !P.busy[route]) el = find(`menu:${route}`) || el;   // 동작 중이면 풀린 뒤 원래 버튼으로 돌아간다
      }
      if (el && !el.disabled) {
        el.focus();
        P.pendingFk = null;
        if (caret !== null && el.setSelectionRange) { try { el.setSelectionRange(caret, caret); } catch (_) { /* 비밀번호 칸 등 */ } }
      } else P.pendingFk = fk;   // 동작 중이라 잠긴 버튼이면 풀린 뒤 다시 포커스를 준다
    }
    P.rendering = false;
  }

  // ------------------------------------------------------------------ 등록
  window.WaskDash.registerView('providers', (body) => {
    P.fromSetup = qs.get('from') === 'setup';
    P.back = qs.get('back') || '';
    P.banner = h('div', { class: 'pv-top' });
    P.grid = h('div', { class: 'pv-main' });
    P.foot = h('p', { class: 'pv-foot muted', role: 'status', 'aria-live': 'polite' });
    P.dialogHost = h('div', { class: 'pv-dialogs' });
    P.root = h('div', { class: 'pv-root' }, P.banner, P.grid, P.foot, P.dialogHost);
    body.appendChild(P.root);
    document.addEventListener('click', (e) => {   // 메뉴 밖을 누르면 닫는다
      if (document.body.contains(P.root) && closesOnOutsideClick(P.menu, !!(e.target.closest && e.target.closest('.pv-menu')))) closeOverlays(null);
    });
    P.root.addEventListener('focusin', () => { if (!P.rendering) P.pendingFk = null; });   // 사용자가 다른 곳으로 옮겼으면 포커스를 되돌리지 않는다
    render();
    load();
    if (window.WaskUsage) window.WaskUsage.subscribe((data) => { P.usage = data; if (document.body.contains(P.root)) render(true); });
    if (window.WaskDash.dev) window.WaskDash.dev.subscribe(() => { if (document.body.contains(P.root)) render(true); });   // 하단 줄의 개발 모드 전환
    // 서비스가 알려 주는 준비 상태가 바뀌면(다른 창에서 선택·로그인) 다시 읽는다
    let lastConnect = null;
    window.WaskDash.onSse('state', (st) => {
      const sig = JSON.stringify(st && st.connect);
      if (lastConnect !== null && sig !== lastConnect) load(true);
      lastConnect = sig;
    });
    // 터미널에서 로그인하고 창으로 돌아오면 다시 읽는다
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !Object.keys(P.busy).length) load(true); });
    window.addEventListener('pagehide', () => { stopStatusPoll(); stopFetchPoll(); for (const id of Object.keys(P.timers.login)) stopLoginPoll(id); });
  });
})();
