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
  const POLL_STATUS_MS = 5000;                       // 터미널 로그인 뒤 상태 다시 읽기(캐시만 읽는 GET)
  const POLL_STATUS_MAX_MS = 5 * 60 * 1000;
  const POLL_LOGIN_MS = 2000;                        // 브라우저 로그인 진행 상태
  const BADGE = {
    experimental: ['실험', 'pv-badge-warn', '약관·계정 위험이 있는 경로입니다. 선택하기 전에 안내를 확인합니다.'],
    recommended: ['권장', 'pv-badge-good', '처음 쓰는 경우 이 경로를 권장합니다.'],
    unverified: ['확인 전', 'pv-badge-low', '유료 관문을 확인하기 전이라 활성 경로로 고를 수 없습니다.'],
    active: ['사용 중', 'pv-badge-active', '지금 질문에 쓰는 경로입니다.'],
  };
  const DESC = {
    'claude.oauth': '이 앱이 브라우저 로그인으로 받은 토큰으로 Claude 를 직접 부릅니다.',
    'claude.cli': '이 PC 에 설치된 Claude Code CLI 를 실행합니다.',
    'gemini.agy': '이 PC 에 설치된 agy CLI 를 실행합니다. 질문과 맥락이 Google 로 전송됩니다.',
    'codex.cli': '이 PC 에 설치된 Codex CLI 를 실행합니다. 질문과 맥락이 OpenAI 로 전송됩니다.',
  };
  const INSTALL = {
    'claude.cli': 'Claude Code CLI 를 설치하고 PATH 에 추가한 뒤 `연결 확인`을 누르세요.',
    'gemini.agy': 'agy CLI 를 설치하고 PATH 에 추가한 뒤 `연결 확인`을 누르세요.',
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
  };
  // 서비스 오류 코드 -> 한 줄 안내. 모르는 코드는 서비스가 준 한 줄 메시지, 그것도 없으면 상태 코드만 보인다
  const API_ERR = {
    rev_conflict: '다른 곳에서 설정이 바뀌어 다시 읽었습니다. 이 경로 사용 버튼을 한 번 더 눌러 주세요.',
    not_eligible: '이 경로는 아직 활성 경로로 고를 수 없습니다.',
    policy_blocked: '이 경로는 지금 사용할 수 없습니다.',
    invalid: '선택한 경로나 모델이 맞지 않습니다.',
    not_installed: 'CLI 가 설치돼 있지 않습니다.',
    login_in_progress: '이미 로그인이 진행 중입니다.',
    unknown_route: '알 수 없는 경로입니다.',
    version_mismatch: '안내 문안이 바뀌었습니다. 다시 확인해 주세요.',
    bad_state: '진행 중인 로그인과 맞지 않는 요청입니다.',
    bad_code: '코드 형식이 맞지 않습니다. 다시 붙여 넣어 주세요.',
    not_implemented: '이 경로의 로그인은 아직 준비되지 않았습니다.',
    adapter_missing: '이 빌드에는 이 경로의 연결 어댑터가 없습니다.',
    bad_token: '요청 토큰이 맞지 않습니다. 페이지를 새로 고치세요.',
  };
  const LOGIN_ERR = {
    login_cancelled: '로그인을 취소했습니다.',
    login_timeout: '로그인 시간이 지났습니다.',
    login_state_mismatch: '로그인 응답이 이 요청과 맞지 않아 버렸습니다.',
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
      case 'rate_limited': return [parts('구독 한도에 도달함', ver(st)), 'warn'];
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
    choice: null,          // 라디오로 고른 카드(화면 표시용). 쓰기는 각 카드의 버튼이 한다
    pick: {},              // route id -> 화면에서 고른 모델 id(저장 전)
    busy: {},              // route id -> 진행 중인 동작 이름
    notes: {},             // route id -> {text, kind}
    flow: {},              // route id -> 로그인 흐름 {kind: terminal|manual|browser, ...}
    code: {},              // route id -> 붙여넣는 중인 코드(다시 그려도 입력을 유지)
    last: '',              // 마지막 기록(footer)
    timers: { status: null, login: {} },
    fromSetup: false, back: '', install: {}, pendingFk: null, forceFk: null, rendering: false, pollSince: 0, pollGiveUp: false,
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
  function errLine(res) {
    const b = res.body || {};
    if (res.status === 429) return '요청이 너무 잦습니다. 잠시 뒤 다시 시도하세요.';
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
        const ids = P.data.routes.map((r) => r.id);
        if (!P.choice || !ids.includes(P.choice)) P.choice = (P.data.selection && P.data.selection.route && ids.includes(P.data.selection.route)) ? P.data.selection.route : (ids.find((id) => !isUnavailable(arr(P.data.routes).find((x) => x.id === id))) || ids[0]);
      }
    } catch (_) {
      P.loadErr = '서비스에 연결하지 못했습니다.';
    }
    P.loading = false;
    syncFlows();
    render(quiet);
    return P.data;
  }
  // 터미널 흐름(로그인·로그아웃)이 서비스 상태에 반영되면 안내를 닫는다. 기다리는 경로가 남아 있으면 5초마다 상태를 다시 읽는다
  function syncFlows() {
    for (const r of arr(P.data && P.data.routes)) {
      const f = P.flow[r.id];
      const st = r.status && r.status.state;
      if (!f || f.kind !== 'terminal' || Date.now() < f.since + 1500) continue;
      if (f.intent === 'login' && (st === 'logged_in' || st === 'expiring')) { delete P.flow[r.id]; note(r.id, '로그인을 확인했습니다.', 'ok'); P.last = `${r.label} 로그인 확인`; }
      if (f.intent === 'logout' && st === 'logged_out') { delete P.flow[r.id]; note(r.id, '로그아웃을 확인했습니다.', 'ok'); P.last = `${r.label} 로그아웃 확인`; }
    }
    const wait = !P.pollGiveUp && arr(P.data && P.data.routes).some((r) => (r.status && r.status.state === 'logging_in') || (P.flow[r.id] && P.flow[r.id].kind === 'terminal'));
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
        for (const id of Object.keys(P.flow)) if (P.flow[id].kind === 'terminal') { delete P.flow[id]; note(id, '기다리는 시간이 지났습니다. 터미널에서 마친 뒤 `연결 확인`을 누르세요.', 'warn'); }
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
      let result = false;
      const close = (v) => { result = v; if (dlg.open) dlg.close(); };
      build(dlg, close);
      dlg.addEventListener('close', () => { dlg.remove(); resolve(result); });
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
    const want = Object.prototype.hasOwnProperty.call(P.pick, r.id) ? P.pick[r.id] : r.model;
    return models.some((m) => m.id === want) ? want : ((models.find((m) => m.default) || models[0] || {}).id ?? null);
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

  async function useRoute(r, modelOverride) {
    await act(r, 'select', async () => {
      if (needsAck(r, 'select') && !(await ensureAck(r))) return;
      const cur = routeById(r.id) || r;
      const model = modelOverride !== undefined ? modelOverride : pickedModel(cur);
      let res = await jpost('/api/providers/select', { route: r.id, model, rev: P.data.rev });
      if (res.status === 409 && res.body && res.body.error === 'notice_required') {
        await load(true);
        const again = routeById(r.id);
        if (again && again.notice) again.notice.acked = false;
        if (!(await ensureAck(again || r))) return;
        res = await jpost('/api/providers/select', { route: r.id, model, rev: P.data.rev });
      }
      if (res.ok) {
        delete P.pick[r.id];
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

  async function login(r) {
    await act(r, 'login', async () => {
      if (needsAck(r, 'login') && !(await ensureAck(r))) return;   // 로그인 전에는 위험 안내(notice)만 요구한다. 전송 안내(transfer)는 경로를 고를 때 받는다(docs/36e 2.4)
      const res = await jpost(`/api/providers/${encodeURIComponent(r.id)}/login`, {});
      const b = res.body || {};
      if (res.status === 202 && b.kind === 'terminal') {
        P.flow[r.id] = { kind: 'terminal', intent: 'login', command: str(b.command), since: Date.now() };
        P.pollGiveUp = false;
        note(r.id, '터미널 창에서 로그인을 마친 뒤 `연결 확인`을 누르세요.', '');
        P.last = `${r.label} 로그인 시작`;
      } else if (res.status === 202 && b.kind === 'browser') {
        P.flow[r.id] = { kind: 'browser', loginId: str(b.login_id), receive: b.receive === 'paste' ? 'paste' : 'loopback', expiresAt: num(b.expires_at), state: b.receive === 'paste' ? 'awaiting_code' : 'awaiting_browser', errorCode: '', since: Date.now() };
        note(r.id, '', '');
        P.last = `${r.label} 로그인 시작`;
        pollLogin(r.id);
      } else if (res.status === 501 && b.error === 'terminal_unavailable') {
        P.flow[r.id] = { kind: 'manual', command: str(b.command) };
        note(r.id, '터미널 창을 열지 못했습니다. 아래 명령을 터미널에 붙여 넣어 실행하세요.', 'warn');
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
    if (f.state === 'awaiting_browser') return '브라우저에서 로그인을 마치세요. 끝나면 자동으로 이어집니다.';
    if (f.state === 'awaiting_code') return '브라우저에서 승인한 뒤 표시되는 코드를 붙여 넣으세요.';
    if (f.state === 'exchanging') return '로그인을 마무리하는 중입니다.';
    if (f.state === 'cancelled') return '로그인을 취소했습니다.';
    if (f.state === 'timeout') return '로그인 시간이 지났습니다. 다시 시도하세요.';
    if (f.state === 'failed') return `로그인에 실패했습니다. ${LOGIN_ERR[f.errorCode] || (f.errorCode ? `오류 코드: ${f.errorCode}` : '')}`.trim();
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
      } else if (res.ok) {
        note(r.id, b.deleted === false ? '보관한 로그인 정보가 없었습니다.' : `로그아웃했습니다. 보관한 로그인 정보를 지웠습니다.${b.revoked === false ? ' 서버 쪽 폐기는 확인하지 못했습니다.' : ''}`, 'ok');
        P.last = '로그아웃';
      } else {
        note(r.id, errLine(res), 'err');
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

  // ------------------------------------------------------------------ 카드
  function badges(r) {
    return arr(r.badges).filter((b) => BADGE[b]).map((b) => h('span', { class: `pv-badge ${BADGE[b][1]}`, title: BADGE[b][2], text: BADGE[b][0] }));
  }
  function modelRow(r) {
    const models = arr(r.models);
    if (!models.length) return null;
    const cur = pickedModel(r);
    if (models.length === 1) return h('p', { class: 'pv-models' }, h('span', { class: 'pv-k', text: '모델' }), h('span', { text: models[0].label }));
    const name = `pv-model-${r.id}`;
    const disabled = !!P.busy[r.id] || isUnavailable(r);   // 어댑터가 없는 경로는 모델도 고를 수 없다
    return h('div', { class: 'pv-models', role: 'radiogroup', 'aria-label': `${r.label} 모델` },
      h('span', { class: 'pv-k', text: '모델' }),
      models.map((m, i) => {
        const id = `${name}-${i}`;
        return h('label', { class: 'pv-model', for: id },
          h('input', { type: 'radio', id, name, value: String(i), checked: m.id === cur, disabled, 'data-fk': `model:${r.id}:${i}`, on: { change: () => chooseModel(r, m.id) } }),
          h('span', { text: m.label }));
      }));
  }
  function statusLine(r) {
    const [text, kind] = stateText(r);
    const f = P.flow[r.id];
    const extra = [];
    if (arr(r.status && r.status.env_keys).length) {   // 변수 이름만 보인다(값은 서비스도 주지 않는다)
      extra.push(h('p', { class: 'pv-env' }, rich(`환경 변수 ${arr(r.status.env_keys).map((k) => `\`${str(k)}\``).join(', ')} 가 있어 실행 때 뺍니다.`)));
    }
    return h('div', { class: 'pv-status-wrap' },
      h('p', { class: `pv-status pv-st-${kind}`, id: `pv-st-${r.id}` }, h('span', { class: 'pv-k', text: '상태' }), h('span', { text }), (f && f.kind === 'terminal') ? h('span', { class: 'pv-wait', text: '터미널 로그인 대기 중' }) : null),
      extra);
  }
  function flowBox(r) {
    const f = P.flow[r.id];
    if (!f) return null;
    const busy = !!P.busy[r.id];
    if (f.kind === 'terminal' || f.kind === 'manual') {
      return h('div', { class: 'pv-flow' },
        f.command ? h('p', { class: 'pv-cmd' }, h('code', { text: f.command }), h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '명령 복사', 'data-fk': `copy:${r.id}`, on: { click: () => copyCommand(r, f.command) } })) : null);
    }
    const line = flowLine(f);
    const open = flowOpen(f);
    return h('div', { class: 'pv-flow' },
      h('p', { class: 'pv-flow-line', text: line }),
      f.expiresAt ? h('p', { class: 'muted pv-flow-sub', text: `제한 시간 ${fmtClock(f.expiresAt)} 까지` }) : null,
      open && f.receive === 'paste' && f.state === 'awaiting_code' ? h('div', { class: 'pv-code' },
        h('label', { class: 'pv-k', for: `pv-code-${r.id}`, text: '승인 코드' }),
        h('input', { type: 'password', id: `pv-code-${r.id}`, class: 'pv-code-input', autocomplete: 'off', spellcheck: 'false', maxlength: '1024', value: P.code[r.id] || '', 'data-fk': `code:${r.id}`,
          on: { input: (e) => { P.code[r.id] = e.target.value; const b = document.getElementById(`pv-send-${r.id}`); if (b) b.disabled = !e.target.value.trim() || busy; }, keydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); sendCode(r); } } } }),
        h('button', { type: 'button', id: `pv-send-${r.id}`, class: 'btn btn-sm', text: '코드 보내기', disabled: busy || !(P.code[r.id] || '').trim(), 'data-fk': `send:${r.id}`, on: { click: () => sendCode(r) } })) : null,
      h('div', { class: 'pv-flow-actions' },
        open ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '취소', disabled: busy, 'data-fk': `cancel:${r.id}`, on: { click: () => cancelLogin(r) } }) : null,
        !open ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '다시 시도', disabled: busy, 'data-fk': `retry:${r.id}`, on: { click: () => { delete P.flow[r.id]; login(r); } } }) : null));
  }
  function gateLine(r) {
    const g = r.gate || {};
    if (isUnavailable(r)) return '';   // 상태 줄이 이미 이유를 말한다
    if (arr(r.badges).includes('unverified')) return '유료 관문 확인 전입니다. 시험은 플레이그라운드에서 할 수 있습니다.';
    if (!r.selectable || g.passed === false) return API_ERR[g.reason] || '이 경로는 지금 고를 수 없습니다.';
    return '';
  }
  function actions(r, active) {
    const st = (r.status && r.status.state) || 'unknown';
    const busy = P.busy[r.id];
    const f = P.flow[r.id];
    const browser = !!(r.login && r.login.kind === 'browser');
    const inFlow = flowOpen(f) || (r.login && r.login.in_progress && browser);
    const unavail = isUnavailable(r);
    const blocked = unavail || !r.selectable || (r.gate && r.gate.passed === false);
    const noCli = st === 'not_installed' || st === 'version_unsupported';
    const loggedOut = ['logged_out', 'not_installed', 'version_unsupported', 'policy_blocked', 'logging_in', 'unknown'].includes(st);   // 로그인 정보가 없거나 모르는 상태에서는 로그아웃을 끈다
    const needAck = !!(r.notice && !r.notice.acked);   // 활성 경로여도 안내 문안이 바뀌어 다시 확인이 필요하면 이 버튼이 그 길이다
    const useDisabled = !!busy || blocked || (active && !needAck && (P.data.selection.model ?? null) === pickedModel(r)) || st === 'policy_blocked';
    const btn = (key, text, onClick, cls, dis, title) => h('button', { type: 'button', class: `btn ${cls || ''}`.trim(), text, disabled: dis || !!busy, title: title || null, 'data-fk': `${key}:${r.id}`, on: { click: onClick } });
    return h('div', { class: 'pv-actions' },
      h('div', { class: 'pv-actions-row' },
        btn('login', browser ? '브라우저에서 로그인' : '터미널에서 로그인', () => login(r), 'btn-ghost', unavail || noCli || inFlow || st === 'policy_blocked'),
        browser ? null : btn('check', r.id === 'gemini.agy' ? '연결 확인(호출 1회)' : '연결 확인', () => check(r), 'btn-ghost', unavail),
        btn('logout', '로그아웃', () => logout(r), 'btn-ghost', unavail || loggedOut)),
      h('div', { class: 'pv-actions-row pv-actions-use' },
        btn('use', '이 경로 사용', () => useRoute(r), '', useDisabled, active ? '지금 쓰는 경로입니다' : (unavail ? '이 빌드에서는 쓸 수 없는 경로입니다' : null))));
  }
  function installBox(r) {
    const st = r.status && r.status.state;
    if (st !== 'not_installed' || !INSTALL[r.id]) return null;
    const open = !!P.install[r.id];
    return h('div', { class: 'pv-install' },
      h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: open ? '설치 안내 닫기' : '설치 안내', 'aria-expanded': String(!!open), 'data-fk': `install:${r.id}`, on: { click: () => { P.install = { ...P.install, [r.id]: !open }; render(); } } }),
      open ? h('p', { class: 'pv-install-text' }, rich(INSTALL[r.id])) : null);
  }
  function noticeButton(r) {
    if (!r.notice) return null;
    const key = `${r.notice.group}.${r.notice.key}`;
    return h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: r.notice.group === 'notice' ? '위험 안내 보기' : '전송 안내 보기', 'data-fk': `notice:${r.id}`, on: { click: () => showNotices(key) } });
  }
  function card(r, idx, count) {
    const checked = P.choice === r.id;
    const active = !!(P.data.selection && P.data.selection.route === r.id);
    const n = P.notes[r.id];
    const gl = gateLine(r);
    const head = h('div', { class: 'pv-head', role: 'radio', 'aria-checked': String(checked), tabindex: checked ? '0' : '-1', 'aria-current': active ? 'true' : null, 'aria-describedby': `pv-st-${r.id}`, 'data-fk': `head:${r.id}`, 'data-route': r.id,
      on: { click: () => { P.choice = r.id; render(); }, keydown: (e) => headKey(e, r) } },
      h('span', { class: 'pv-dot', 'aria-hidden': 'true', text: checked ? '◉' : '○' }),
      h('span', { class: 'pv-title', text: r.label }),
      h('span', { class: 'pv-badges' }, badges(r)));
    return h('article', { class: `pv-card${checked ? ' pv-checked' : ''}${active ? ' pv-active' : ''}${isUnavailable(r) ? ' pv-unavail' : ''}`, 'aria-label': r.label, 'data-route': r.id },
      head,
      h('div', { class: 'pv-body' },
        statusLine(r),
        h('p', { class: 'pv-desc', text: DESC[r.id] || '' }),
        gl ? h('p', { class: 'pv-gate', text: gl }) : null,
        P.data.tiers_ignored && active ? h('p', { class: 'pv-gate', text: '고급 설정의 tier 별 지정은 아직 반영하지 않습니다.' }) : null,
        modelRow(r),
        installBox(r),
        flowBox(r),
        h('div', { class: 'pv-tools' }, noticeButton(r)),
        actions(r, active),
        h('p', { class: `pv-note${n && n.kind ? ` pv-note-${n.kind}` : ''}`, role: 'status', 'aria-live': 'polite' }, n ? rich(n.text) : (P.busy[r.id] ? '처리 중…' : ''))));
  }
  function headKey(e, r) {
    const ids = arr(P.data.routes).map((x) => x.id);
    const i = ids.indexOf(r.id);
    let j = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % ids.length;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + ids.length) % ids.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = ids.length - 1;
    else if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); P.choice = r.id; render(); return; }
    if (j === null) return;
    e.preventDefault();
    P.choice = ids[j];
    P.forceFk = `head:${ids[j]}`;   // 다시 그린 뒤 포커스는 새로 고른 카드로 간다
    render();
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
    children.push(h('p', { class: 'pv-lead' }, '질문과 맥락은 고른 회사로 전송됩니다. ',
      h('button', { type: 'button', class: 'btn btn-ghost btn-sm', text: '전송 내용 보기', 'data-fk': 'transfer', on: { click: () => showNotices(null) } })));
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
    const sig = JSON.stringify([P.data, P.loadErr, P.loading, P.notes, P.flow, P.busy, P.choice, P.pick, P.last, P.install, P.fromSetup]);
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
      const routes = arr(P.data.routes);
      routes.forEach((r, i) => P.grid.appendChild(card(r, i, routes.length)));
    }
    P.foot.textContent = footEl();
    if (fk) {
      const find = (k) => P.root.querySelector(`[data-fk="${k.replace(/"/g, '')}"]`);
      let el = find(fk);
      if (el && el.disabled) {   // 눌러서 잠긴 버튼이면(예: 이미 사용 중이 된 `이 경로 사용`) 같은 카드의 머리로 포커스를 옮긴다
        const route = fk.split(':')[1];
        if (route && !P.busy[route]) el = find(`head:${route}`) || el;   // 동작 중이면 풀린 뒤 원래 버튼으로 돌아간다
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
    P.grid = h('div', { class: 'pv-grid', role: 'radiogroup', 'aria-label': '모델 경로' });
    P.foot = h('p', { class: 'pv-foot muted', role: 'status', 'aria-live': 'polite' });
    P.dialogHost = h('div', { class: 'pv-dialogs' });
    P.root = h('div', { class: 'pv-root' }, P.banner, P.grid, P.foot, P.dialogHost);
    body.appendChild(P.root);
    P.root.addEventListener('focusin', () => { if (!P.rendering) P.pendingFk = null; });   // 사용자가 다른 곳으로 옮겼으면 포커스를 되돌리지 않는다
    render();
    load();
    // 서비스가 알려 주는 준비 상태가 바뀌면(다른 창에서 선택·로그인) 다시 읽는다
    let lastConnect = null;
    window.WaskDash.onSse('state', (st) => {
      const sig = JSON.stringify(st && st.connect);
      if (lastConnect !== null && sig !== lastConnect) load(true);
      lastConnect = sig;
    });
    // 터미널에서 로그인하고 창으로 돌아오면 다시 읽는다
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !Object.keys(P.busy).length) load(true); });
    window.addEventListener('pagehide', () => { stopStatusPoll(); for (const id of Object.keys(P.timers.login)) stopLoginPoll(id); });
  });
})();
