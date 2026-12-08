/* 구독 사용량 표시 (docs/36h 7절). `GET /api/usage` 를 한 곳에서 읽어 여러 화면(제공자 카드, 상단 줄, playground)에 나눠 준다.
 * 모델·서비스에서 온 문자열은 모두 textContent/텍스트 노드로만 넣는다(HTML 문자열 삽입 API, 인라인 스타일 속성 없음. CSP style-src 'self').
 * 막대는 <progress> 요소다(값은 속성, 색은 CSS 클래스). 화면에는 계정·플랜·토큰 값을 표시하지 않는다(서비스도 응답에 넣지 않는다).
 * app.js 의 등록부(window.WaskDash)는 쓰지 않는다. 이 파일은 보기를 만들지 않고 자기 전역 하나(window.WaskUsage)만 내보낸다.
 */
'use strict';

(() => {
  // @pure-start usage  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM·전역 상태를 쓰지 않는다)
  const WARN_PCT = 70;       // 이 값 이상이면 주의
  const DANGER_PCT = 90;     // 이 값 이상이면 위험
  const MSG = {
    unsupported: '이 경로는 사용량을 알 수 없습니다',
    not_ready: '로그인하면 사용량을 보입니다',
    emptyEvent: '아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다',
    emptyCommand: '곧 받아옵니다',
    allReset: '모든 창이 리셋됐습니다(새 값을 받기 전)',
    noWindows: '받은 창이 없습니다',
    reset: '리셋됨(확인 전)',
    eventNote: '질문 중에 받은 값이라 다른 곳에서 쓴 양은 다음 질문 뒤에 반영됩니다',
    basis: '기준',
    warnTip: '다른 창이 90% 이상입니다',
    exhaust: '이 속도면 리셋 전 소진 예상',
    extra: '추가 사용량 사용 중',
    limit: '한도 도달',
  };
  const isNum = (v) => typeof v === 'number' && isFinite(v);
  const txt = (v) => (v === null || v === undefined ? '' : String(v));

  // 사용률(정수 0~100 또는 null)과 창 상태(ok·warn·full·null)에서 단계(ok·warn·danger·none)를 정한다
  function levelOf(pct, status) {
    if (isNum(pct)) return pct >= DANGER_PCT ? 'danger' : pct >= WARN_PCT ? 'warn' : 'ok';
    if (status === 'full') return 'danger';
    if (status === 'warn') return 'warn';
    if (status === 'ok') return 'ok';
    return 'none';
  }
  // 퍼센트를 모르는 창의 글자: 상태만 있으면 한도 도달·주의로 말하고, 그 밖은 줄표
  function pctText(pct, status) {
    if (isNum(pct)) return `${Math.max(0, Math.min(100, Math.round(pct)))}%`;
    if (status === 'full') return '한도 도달';
    if (status === 'warn') return '주의';
    return '—';
  }
  // 막대 값(0~100). 모르는 값은 상태로만 채운다(한도 도달은 가득, 주의는 임계 지점, 그 밖은 0)
  function barValue(pct, status) {
    if (isNum(pct)) return Math.max(0, Math.min(100, Math.round(pct)));
    if (status === 'full') return 100;
    if (status === 'warn') return WARN_PCT;
    return 0;
  }
  // 리셋까지 남은 시간. 리셋 시각이 지났으면 새 값을 받기 전이라 0% 로 보지 않고 "리셋됨(확인 전)"
  function fmtRemain(resetsAt, now) {
    if (!isNum(resetsAt) || !isNum(now)) return '';
    const d = resetsAt - now;
    if (d <= 0) return MSG.reset;
    const total = Math.floor(d / 60);
    if (total < 1) return '1분 안에 리셋';
    const days = Math.floor(total / 1440);
    const hours = Math.floor((total % 1440) / 60);
    const mins = total % 60;
    if (days > 0) return hours > 0 ? `${days}일 ${hours}시간 뒤` : `${days}일 뒤`;
    if (hours > 0) return mins > 0 ? `${hours}시간 ${mins}분 뒤` : `${hours}시간 뒤`;
    return `${mins}분 뒤`;
  }
  // 리셋 시각의 날짜(브라우저 지역 시간): "12/10 14:30"
  function fmtDate(ts) {
    if (!isNum(ts)) return '';
    const d = new Date(ts * 1000);
    const z = (n) => String(n).padStart(2, '0');
    return `${d.getMonth() + 1}/${d.getDate()} ${z(d.getHours())}:${z(d.getMinutes())}`;
  }
  // 리셋까지 남은 시간. 하루가 넘으면 날짜를 덧붙인다("2일 1시간 뒤 (12/10 14:30)")
  function fmtReset(resetsAt, now) {
    const r = fmtRemain(resetsAt, now);
    if (r && isNum(resetsAt) && isNum(now) && resetsAt - now > 86400) return `${r} (${fmtDate(resetsAt)})`;
    return r;
  }
  // 한도 도달 문구: "한도 도달, 2시간 13분 뒤 리셋". 리셋을 모르면 "한도 도달"
  function limitLabel(resetsAt, now) {
    const r = fmtReset(resetsAt, now);
    if (!r || r === MSG.reset) return MSG.limit;
    const m = r.match(/^(.*?)( \(.*\))?$/);
    const base = m ? m[1] : r;
    const date = m && m[2] ? m[2] : '';
    return `${MSG.limit}, ${base}${base.endsWith('뒤') ? ' 리셋' : ''}${date}`;
  }
  // 값을 받은 지 얼마나 됐는지
  function fmtAgo(asOf, now) {
    if (!isNum(asOf) || !isNum(now)) return '';
    const d = Math.max(0, now - asOf);
    const total = Math.floor(d / 60);
    if (total < 1) return '방금 받은 값';
    const days = Math.floor(total / 1440);
    const hours = Math.floor((total % 1440) / 60);
    const mins = total % 60;
    if (days > 0) return `${days}일 전 값`;
    if (hours > 0) return mins > 0 ? `${hours}시간 ${mins}분 전 값` : `${hours}시간 전 값`;
    return `${mins}분 전 값`;
  }
  // 창 하나의 표시 값
  function winModel(w, now, binding) {
    const passed = !!(w && w.reset_passed);
    const pct = w && isNum(w.used_pct) ? w.used_pct : null;
    const status = w ? w.status || null : null;
    const level = passed ? 'none' : levelOf(pct, status);
    const atLimit = !passed && ((isNum(pct) && pct >= 100) || status === 'full');
    const used = isNum(pct) ? Math.max(0, Math.min(100, Math.round(pct))) : null;
    const detail = passed ? '—' : used !== null ? `${used}% 사용 · ${100 - used}% 남음` : pctText(pct, status);
    return {
      id: txt(w && w.id), label: txt(w && w.label) || txt(w && w.id), scope: w ? w.scope || null : null,
      basis: !!(w && binding && w.id === binding), passed, level, pct, value: passed ? 0 : barValue(pct, status),
      pctText: passed ? '—' : pctText(pct, status), detail, atLimit, exhaust: !passed && !!(w && w.exhaust === true),
      remain: passed ? MSG.reset : fmtReset(w && w.resets_at, now),
      limitText: atLimit ? limitLabel(w && w.resets_at, now) : '',
    };
  }
  // 창 목록: 서비스가 준 순서 그대로(막대에 보이는 창은 binding id 로 표시한다. 여기서 다시 고르지 않는다)
  function orderWindows(windows) {
    return Array.isArray(windows) ? windows.filter((w) => w && typeof w === 'object') : [];
  }
  function stateMessage(v) {
    const st = v ? v.state : '';
    if (st === 'unsupported') return MSG.unsupported;
    if (st === 'not_ready') return MSG.not_ready;
    if (st === 'empty') return v.route === 'claude.cli' ? MSG.emptyEvent : MSG.emptyCommand;
    if (st === 'ok') {
      const ws = Array.isArray(v.windows) ? v.windows : [];
      if (!ws.length) return MSG.noWindows;
      if (!v.binding) return MSG.allReset;
    }
    return '';
  }
  // 경로 하나의 표시 값. now 는 서비스 시계 기준 초
  function viewModel(v, now) {
    const msg = stateMessage(v);
    const ws = orderWindows(v && v.windows).map((w) => winModel(w, now, v && v.binding));
    const main = ws.find((w) => w.basis && !w.passed) || null;
    const pct = main ? main.pct : (v && isNum(v.pct) ? v.pct : null);
    const level = main ? main.level : 'none';
    const limit = !!(main && main.atLimit);
    return {
      route: txt(v && v.route), state: txt(v && v.state), message: msg,
      provider: txt(v && (v.provider || v.label || v.route)), model: txt(v && v.model),
      tier: txt(v && v.tier_label), effort: txt(v && v.effort_label),
      stale: !!(v && v.stale), asOf: fmtAgo(v && v.as_of, now), eventNote: v && v.source === 'event' ? MSG.eventNote : '',
      main, pct, level, value: main ? main.value : 0, text: main ? (limit ? main.limitText : main.pctText) : '', limit, windows: ws, shows: !msg || !!ws.length,
      warn: !!(main && v && v.warn === true), extra: !!(v && v.extra === true),
    };
  }
  // 상단 줄·작은 막대의 한 줄 요약("제공자 · NN%"). 값을 보일 수 없는 상태는 빈 글
  function summaryText(v, now) {
    const m = viewModel(v, now);
    if (m.state !== 'ok' || !m.main) return '';
    return `${m.provider} · ${m.text}${m.warn ? ' !' : ''}`;
  }
  // 마우스를 올렸을 때의 모든 창
  function titleText(v, now) {
    const m = viewModel(v, now);
    if (m.message && !m.windows.length) return m.message;
    const lines = m.windows.map((w) => `${w.label} ${w.detail}${w.remain ? ` · ${w.remain}` : ''}${w.basis ? ` · ${MSG.basis}` : ''}`);
    for (const w of m.windows) if (w.exhaust) lines.push(`${w.label}: ${MSG.exhaust}`);
    if (m.warn) lines.push(MSG.warnTip);
    if (m.extra) lines.push(MSG.extra);
    if (m.asOf) lines.push(m.stale ? `${m.asOf}(오래됨)` : m.asOf);
    return lines.join('\n');
  }
  // 질의 기록의 한도 표지(record.limit: {reason, resets_at, scope, held?}). 짧은 글과 설명. 한도가 아니면 null
  const LIMIT_REASON = { quota_exhausted: '한도 도달', rate_limited: '한도 도달', overloaded: '서버 혼잡' };
  function limitBadge(limit, now) {
    if (!limit || typeof limit !== 'object' || !LIMIT_REASON[limit.reason]) return null;
    const short = LIMIT_REASON[limit.reason];
    if (limit.reason === 'overloaded') return limit.partial ? { short: '서버 혼잡(자세한 답)', long: '자세한 답이 서버 혼잡으로 끝나 빠른 답만 전달됐습니다', level: 'warn' }
      : { short, long: '제공자 서버가 혼잡해 답하지 못했습니다', level: 'warn' };
    const ra = limit.resets_at;
    let long = limit.partial ? '자세한 답이 사용 한도에 걸려 빠른 답만 전달됐습니다' : '사용 한도에 도달해 답 대신 안내를 보냈습니다';
    if (limit.partial) return { short: '한도 도달(자세한 답)', long: isNum(ra) && isNum(now) && ra > now ? `${long} · ${fmtDate(ra)} 리셋(${fmtRemain(ra, now)})` : long, level: 'danger' };
    if (isNum(ra) && isNum(now) && ra > now) long += ` · ${fmtDate(ra)} 리셋(${fmtRemain(ra, now)})`;
    if (limit.held) long += ' · 한도 동안 호출하지 않음';
    return { short, long, level: 'danger' };
  }
  // 경로 상태(GET /api/providers 의 status: rate_limited 의 resets_at)의 한 줄: "사용 한도에 도달함 · 12/15 14:17 리셋(6일 16시간 뒤)"
  function limitStatusText(st, now) {
    const ra = st && st.resets_at;
    const head = '사용 한도에 도달함';
    return isNum(ra) && isNum(now) && ra > now ? `${head} · ${fmtDate(ra)} 리셋(${fmtRemain(ra, now)})` : head;
  }
  // playground 보내기 전 경고 한 줄: 사용량 조회가 그 경로의 막대 창이 한도에 닿았다고 알려 줄 때(보내기는 막지 않는다). 아니면 빈 글
  function sendWarning(v, now) {
    const m = viewModel(v, now);
    if (m.state !== 'ok' || !m.limit || !m.main) return '';
    const ra = m.main && v ? (orderWindows(v.windows).find((w) => w.id === v.binding) || {}).resets_at : null;
    const when = isNum(ra) && isNum(now) && ra > now ? ` ${fmtDate(ra)}(${fmtRemain(ra, now)}) 리셋 예정입니다.` : '';
    return `이 경로는 사용 한도에 도달했습니다.${when} 보내도 한도 안내만 받습니다.`;
  }
  // 경로 id 로 경로의 보기 찾기. 응답의 routes 배열에서 한 경로를 고른다(없으면 null)
  function pickRoute(data, id) {
    const list = data && Array.isArray(data.routes) ? data.routes : [];
    return list.find((r) => r && r.route === id) || null;
  }
  // @pure-end usage

  // ------------------------------------------------------------------ 도움 함수
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') el.textContent = String(v);
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const k of kids.flat(Infinity)) {
      if (k === null || k === undefined || k === false) continue;
      el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
    }
    return el;
  }

  // ------------------------------------------------------------------ 공유 읽기
  const POLL_MS = 20000;
  const U = { data: null, status: 0, skew: 0, subs: new Set(), timer: null, busy: false };
  const nowSrv = () => Date.now() / 1000 + U.skew;
  function notify() {
    for (const fn of Array.from(U.subs)) { try { fn(U.data, U.status); } catch (_) { /* 한 구독의 오류가 다른 구독을 막지 않는다 */ } }
  }
  async function load() {
    if (U.busy) return;
    U.busy = true;
    try {
      const r = await fetch('/api/usage', { headers: { Accept: 'application/json' }, cache: 'no-store' });
      U.status = r.status;
      if (r.ok) {
        const body = await r.json();
        if (body && Array.isArray(body.routes)) {
          U.data = body;
          if (isNum(body.now)) U.skew = body.now - Date.now() / 1000;
        }
      } else if (r.status === 404) {
        U.data = null;     // 사용량을 모르는 서비스: 아무것도 그리지 않는다
      }
    } catch (_) { /* 서비스에 닿지 않으면 마지막 값을 유지한다 */ }
    U.busy = false;
    notify();
  }
  function schedule() {
    if (U.timer || !U.subs.size) return;
    U.timer = setTimeout(() => {
      U.timer = null;
      if (!document.hidden && U.subs.size) load();
      schedule();
    }, POLL_MS);
  }
  function subscribe(fn) {
    if (typeof fn !== 'function') return () => {};
    const first = U.subs.size === 0;
    U.subs.add(fn);
    if (first || !U.data) load(); else fn(U.data, U.status);
    schedule();
    return () => unsubscribe(fn);
  }
  function unsubscribe(fn) {
    U.subs.delete(fn);
    if (!U.subs.size && U.timer) { clearTimeout(U.timer); U.timer = null; }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && U.subs.size) load(); });

  // ------------------------------------------------------------------ 그리기
  // 한도에 닿은 창은 막대를 그리지 않고 문구만 보인다(위험 색)
  function limitEl(m) {
    return h('span', { class: 'us-limit us-tx-danger', text: m.text });
  }
  function barEl(m, small) {
    return h('progress', { class: `us-bar us-lv-${m.level}${m.stale ? ' us-stale' : ''}${small ? ' us-bar-sm' : ''}`, max: 100, value: m.value, 'aria-label': `사용률 ${m.text || '없음'}` });
  }
  // 막대에 보이지 않는 다른 창이 90% 이상일 때 막대 옆에 붙는 작은 경고 표시
  function warnEl() {
    return h('span', { class: 'us-warn', title: MSG.warnTip, 'aria-label': MSG.warnTip, text: '!' });
  }
  // 한 줄 막대: 작은 막대 + "NN%" (playground 선택 줄, 상단 줄 보조). 값을 보일 수 없으면 글만
  function lineEl(v) {
    const m = viewModel(v, nowSrv());
    const wrap = h('span', { class: `us-line${m.stale ? ' us-stale' : ''}`, title: titleText(v, nowSrv()) });
    if (!m.main) { wrap.appendChild(h('span', { class: 'us-msg', text: m.message || '사용량 정보 없음' })); return wrap; }
    if (m.limit) wrap.appendChild(limitEl(m));
    else {
      wrap.appendChild(barEl(m, true));
      wrap.appendChild(h('span', { class: `us-pct us-tx-${m.level}`, text: m.text }));
    }
    if (m.warn) wrap.appendChild(warnEl());
    return wrap;
  }
  // 제공자 카드의 블록: 다음 한도에 가장 가까운 창(binding)의 막대, 모든 창의 상세, 마지막 갱신
  function blockEl(v) {
    const now = nowSrv();
    const m = viewModel(v, now);
    const root = h('div', { class: `us-block${m.stale ? ' us-stale' : ''}`, 'data-usage-route': m.route });
    root.appendChild(h('p', { class: 'us-head', text: '구독 사용량' }));
    if (m.message && !m.windows.length) { root.appendChild(h('p', { class: 'us-msg', text: m.message })); return root; }
    if (m.main) {
      root.appendChild(h('div', { class: 'us-main' },
        m.limit ? limitEl(m) : [barEl(m, false), h('span', { class: `us-pct us-tx-${m.level}`, text: m.text })],
        m.warn ? warnEl() : null,
        h('span', { class: 'us-main-label', text: m.limit ? m.main.label : `${m.main.label}${m.main.remain ? ` · ${m.main.remain}` : ''}` })));
    } else if (m.message) {
      root.appendChild(h('p', { class: 'us-msg', text: m.message }));
    }
    if (m.windows.length) {
      root.appendChild(h('ul', { class: 'us-wins', 'aria-label': '창별 사용량' }, m.windows.map((w) => h('li', { class: `us-win us-lv-${w.level}${w.passed ? ' us-passed' : ''}${w.basis ? ' us-basis' : ''}` },
        h('span', { class: 'us-win-label', text: w.label }),
        w.basis ? h('span', { class: 'us-win-basis', text: MSG.basis }) : null,
        w.atLimit ? h('span', { class: 'us-limit us-tx-danger', text: MSG.limit })
          : h('progress', { class: `us-bar us-bar-sm us-lv-${w.level}`, max: 100, value: w.value, 'aria-label': `${w.label} ${w.detail}` }),
        h('span', { class: `us-win-detail us-tx-${w.level}`, text: w.atLimit ? '' : w.detail }),
        h('span', { class: 'us-win-remain', text: w.remain }),
        w.exhaust ? h('span', { class: 'us-win-ex', title: MSG.exhaust, 'aria-label': MSG.exhaust, text: '소진 예상' }) : null))));
      for (const w of m.windows) if (w.exhaust) root.appendChild(h('p', { class: 'us-note', text: `${w.label}: ${MSG.exhaust}` }));
    }
    if (m.extra) root.appendChild(h('p', { class: 'us-note', text: MSG.extra }));
    const foot = [m.asOf ? (m.stale ? `${m.asOf}(오래됨)` : m.asOf) : '', m.eventNote].filter(Boolean).join(' · ');
    if (foot) root.appendChild(h('p', { class: 'us-foot', text: foot }));
    return root;
  }

  // 상단 상태 줄: 지금 쓰는 경로의 한 줄 요약. 요약할 값이 없으면 숨긴다
  function mountHeader() {
    const el = document.getElementById('usage-line');
    if (!el) return;
    subscribe((data) => {
      const v = data ? pickRoute(data, data.active) : null;
      const s = v ? summaryText(v, nowSrv()) : '';
      el.hidden = !s;
      el.textContent = s ? `사용량 ${s}` : '';
      el.title = s ? titleText(v, nowSrv()) : '';
      const m = v ? viewModel(v, nowSrv()) : null;
      el.className = `meta us-top${m && m.level !== 'none' ? ` us-tx-${m.level}` : ''}${m && m.stale ? ' us-stale' : ''}`;
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountHeader); else mountHeader();

  window.WaskUsage = Object.freeze({
    subscribe, unsubscribe, get: () => U.data, nowSec: nowSrv, blockEl, lineEl, limitBadge, limitStatusText, sendWarning,
    pick: (id) => pickRoute(U.data, id), activeId: () => (U.data ? U.data.active : null),
  });
})();
