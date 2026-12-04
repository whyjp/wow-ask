/* 와스크 개선 현황: 데이터 파일 하나(eval_artifact_export.py 산출물)의 표를 읽어 그린다. */

// ---------------------------------------------------------------- 데이터셋(같은 파일의 표 하나씩)
dash.loader('info', { description: '내보내기 파일의 info 표(내보낸 시각, 문항 세트 해시, 문항 표의 기준선·최신 실행)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.info; if (!t) throw new Error('내보내기 파일에 info 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('questions', { description: '내보내기 파일의 questions 표', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.questions; if (!t) throw new Error('내보내기 파일에 questions 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('checks', { description: '내보내기 파일의 checks 표', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.checks; if (!t) throw new Error('내보내기 파일에 checks 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('runs', { description: '내보내기 파일의 runs 표(보여 줄 측정 실행)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.runs; if (!t) throw new Error('내보내기 파일에 runs 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('scores', { description: '내보내기 파일의 scores 표', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.scores; if (!t) throw new Error('내보내기 파일에 scores 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('check_results', { description: '내보내기 파일의 check_results 표', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.check_results; if (!t) throw new Error('내보내기 파일에 check_results 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('noise', { description: '내보내기 파일의 noise 표(반복 실행의 문항별 표준편차, 같은 문항의 단일 실행 acc)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.noise; if (!t) throw new Error('내보내기 파일에 noise 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('db_meta', { description: '내보내기 파일의 db_meta 표(로컬 DB 규모, 빌드 시각, 검증 결과 개수)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.db_meta; if (!t) throw new Error('내보내기 파일에 db_meta 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('db_tables', { description: '내보내기 파일의 db_tables 표(로컬 DB 표별 행 수)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.db_tables; if (!t) throw new Error('내보내기 파일에 db_tables 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('db_sources', { description: '내보내기 파일의 db_sources 표(병합한 출처)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.db_sources; if (!t) throw new Error('내보내기 파일에 db_sources 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('db_checks', { description: '내보내기 파일의 db_checks 표(교차 검증 규칙별 결과)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.db_checks; if (!t) throw new Error('내보내기 파일에 db_checks 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('db_build', { description: '내보내기 파일의 db_build 표(build.py check 의 점검 줄)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.db_build; if (!t) throw new Error('내보내기 파일에 db_build 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('compare', { description: '내보내기 파일의 compare 표(두 실행의 같은 지표, 방향과 변화의 의미)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.compare; if (!t) throw new Error('내보내기 파일에 compare 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('compare_prev', { description: '내보내기 파일의 compare_prev 표(두 실행의 같은 지표, 방향과 변화의 의미)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.compare_prev; if (!t) throw new Error('내보내기 파일에 compare_prev 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('recount', { description: '내보내기 파일의 recount 표(실행별 피할 수 있던 원격 호출을 세트 v2·v3 라벨로 센 값)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.recount; if (!t) throw new Error('내보내기 파일에 recount 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('gaps', { description: '내보내기 파일의 gaps 표(데이터 공백과 채움 상태, 손으로 관리)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.gaps; if (!t) throw new Error('내보내기 파일에 gaps 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('harness_evidence', { description: '내보내기 파일의 harness_evidence 표(하네스 근거 수치, 손으로 관리)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.harness_evidence; if (!t) throw new Error('내보내기 파일에 harness_evidence 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('harness_items', { description: '내보내기 파일의 harness_items 표(하네스 개선별 상태, 손으로 관리)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.harness_items; if (!t) throw new Error('내보내기 파일에 harness_items 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });
dash.loader('tools', { description: '내보내기 파일의 tools 표(wowlocal 도구 목록, 손으로 관리)', fn: ({ answer }) => { const t = answer && answer.tables && answer.tables.tools; if (!t) throw new Error('내보내기 파일에 tools 표가 없다'); return { columns: t.columns, data: t.rows, meta: answer.meta || [] }; } });

// ---------------------------------------------------------------- 계산
dash.calc('gap_summary', {
  inputs: ['gaps'],
  title: '공백 상태별 개수',
  description: '데이터 공백 표의 상태(채움, 일부 남음, 원격 유지, 하지 않음)별 줄 수',
  fn: (gaps) => {
    const n = (s) => gaps.filter((g) => g.state === s).length;
    return [{ key: 'all', filled: n('채움'), partial: n('일부 남음'), remote: n('원격 유지'), skipped: n('하지 않음') }];
  },
});

dash.calc('harness_summary', {
  inputs: ['harness_items'],
  title: '하네스 개선 상태별 개수',
  description: '개선별 상태 표에서 완료, 측정만, 그 밖의 줄 수',
  fn: (items) => {
    const n = (s) => items.filter((h) => h.state === s).length;
    return [{ key: 'all', done: n('완료'), measured: n('측정만'), other: items.length - n('완료') - n('측정만') }];
  },
});

dash.calc('tool_summary', {
  inputs: ['tools'],
  title: '로컬 도구 개수',
  description: '도구 표의 전체 줄 수와 iter-03 대비 신규 줄 수, 그 차이(기존)',
  fn: (tools) => {
    const nNew = tools.filter((t) => t.state === '신규').length;
    return [{ key: 'all', n: tools.length, n_new: nNew, n_old: tools.length - nNew }];
  },
});

dash.calc('q_compare', {
  inputs: ['questions', 'scores', 'info'],
  title: '문항별 기준선과 최신 acc',
  description: '문항마다 기준선 실행과 최신 실행의 acc(info 의 question_base, question_latest)와 그 차이',
  fn: (questions, scores, info) => {
    const bt = (info[0] || {}).question_base;
    const lt = (info[0] || {}).question_latest;
    const pick = (tag) => new Map(scores.filter((s) => s.tag === tag && s.acc !== null && s.acc !== undefined).map((s) => [s.qid, s.acc]));
    const bm = pick(bt);
    const lm = pick(lt);
    return questions.map((q) => {
      const b = bm.has(q.id) ? bm.get(q.id) : null;
      const l = lm.has(q.id) ? lm.get(q.id) : null;
      return { id: q.id, base: b, latest: l, delta: b === null || l === null ? null : Math.round((l - b) * 10) / 10 };
    });
  },
});

// ---------------------------------------------------------------- 도우미
const nf = (spec) => (v) => d3.format(spec)(v);
window.hc = {
  fmt: {
    n0: nf(',.0f'), n1: nf(',.1f'), n2: nf(',.2f'), n3: nf(',.3f'), sign1: nf('+.1f'),
    usd2: (v) => '$' + d3.format(',.2f')(v), usd3: (v) => '$' + d3.format('.4f')(v),
    text: (v) => String(v), time: (v) => String(v).slice(0, 16).replace('T', ' '),
    auto: (v) => (Number.isInteger(v) ? d3.format(',')(v) : d3.format(',.3~f')(v)),
    ban: (v) => '판 ' + v,
  },
  f1: (v) => (v === null || v === undefined ? '—' : Number(v).toFixed(1)),
  sign: (v) => (v === null || v === undefined ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(1)),
  tone: (v) => (v === null || v === undefined || Math.abs(v) < 0.05 ? 'hc-flat' : v > 0 ? 'hc-up' : 'hc-down'),
  settle: (el, st) => { if (st !== 'loading') el.classList.remove('dash-skeleton'); },
  stateTone: { '채움': 'hc-s-ok', '일부 남음': 'hc-s-warn', '남음': 'hc-s-bad', '원격 유지': 'hc-s-mute', '하지 않음': 'hc-s-mute',
    '신규': 'hc-s-info', '기존': 'hc-s-mute',
    '완료': 'hc-s-ok', '일부 병합': 'hc-s-warn', '진행 중': 'hc-s-warn', '설계 완료': 'hc-s-info', '측정만': 'hc-s-mute', '미착수': 'hc-s-mute' },
  statusText: { pass: '통과', warn: '경고', fail: '실패' },
  statusTone: { pass: 'hc-s-ok', warn: 'hc-s-warn', fail: 'hc-s-bad' },
  statusMark: { pass: '✓ ', warn: '! ', fail: '✕ ' },
  sevText: { fail: '실패 시 빌드 중단', warn: '경고만' },
  cats: { growth: '성장', quest: '퀘스트', location: '위치', situation: '상황', profession: '전문기술', gear: '장비', reputation: '평판', dungeon: '던전', other: '기타' },
  gaps: { data: 'data (데이터 부족)', harness: 'harness (도구·프롬프트 부족)', both: 'both (둘 다)', none: 'none (공백 없음 예상)' },
  types: {
    tool_call: '도구 호출', gate: '선행 조건', level_fit: '레벨 적합', faction_fit: '진영 적합', state_first: '상태 우선',
    provenance: '출처 표기', conflict: '충돌 처리', no_unsupported_claim: '지어내지 않기', clarify: '되묻기', scope: '범위',
    alias: '별칭', category: '범주', auto: '자동',
  },
  ui: { sort: 'id', dir: 1, open: null },
};

// 데이터 유무에 따라 읽기 실패 안내 전환(그리기 밖에서는 hidden 만 바꾼다)
dash.onData(() => {
  const failed = ['runs', 'info', 'questions', 'db_meta', 'gaps'].some((id) => ['error', 'missing'].includes(dash.data(id).status));
  document.querySelectorAll('#load-failed').forEach((el) => { el.hidden = !failed; });
});

// ---------------------------------------------------------------- 문장·카드의 숫자 하나
// data-source, data-field, 그리고 data-row(순번) 또는 data-where(열=값)로 한 칸을 찾아 data-fmt 모양으로 쓴다.
dash.draw('v', (el) => {
  const d = dash.data(el.dataset.source);
  hc.settle(el, d.status);
  let row = null;
  if (d.status === 'ok' && Array.isArray(d.data)) {
    if (el.dataset.where) {
      const i = el.dataset.where.indexOf('=');
      const k = el.dataset.where.slice(0, i);
      const val = decodeURIComponent(el.dataset.where.slice(i + 1));
      row = d.data.find((r) => String(r[k]) === val) || null;
    } else {
      row = d.data[Number(el.dataset.row || 0)] || null;
    }
  }
  const v = row ? row[el.dataset.field] : null;
  const f = hc.fmt[el.dataset.fmt || 'text'] || hc.fmt.text;
  el.textContent = v === null || v === undefined ? '—' : f(v);
});

// ---------------------------------------------------------------- 표 본문: th 의 data-field·data-fmt·class 를 따라 칸을 만든다
dash.draw('rows', (tb) => {
  const table = tb.closest('table');
  if (!table) return;
  const d = dash.data(table.dataset.source);
  tb.replaceChildren();
  const cols = [...table.querySelectorAll('thead th')].map((th) => ({
    field: th.dataset.field, fmt: th.dataset.fmt || 'text',
    cls: [...th.classList].filter((c) => c === 'hc-num' || c === 'hc-nw' || c === 'hc-key' || /^hc-w\d$/.test(c)).join(' '),
  }));
  if (d.status === 'error' || d.status === 'missing') {
    const tr = document.createElement('tr');
    tr.className = 'hc-err';
    const td = document.createElement('td');
    td.colSpan = cols.length;
    td.textContent = '이 표를 읽지 못했다. Sources에서 파일 상태를 확인할 수 있다.';
    tr.appendChild(td);
    tb.appendChild(tr);
    return;
  }
  if (d.status !== 'ok') return;
  const keyField = table.dataset.rowKey;
  d.data.forEach((r) => {
    const tr = document.createElement('tr');
    if (keyField) tr.dataset.key = String(r[keyField]);
    cols.forEach((c) => {
      const td = document.createElement('td');
      if (c.cls) td.className = c.cls;
      const v = r[c.field];
      if (c.fmt === 'state' || c.fmt === 'label') {
        if (v === null || v === undefined || v === '') { td.textContent = '—'; } else {
          const chip = document.createElement('span');
          chip.className = 'hc-chip ' + (c.fmt === 'state' ? (hc.stateTone[v] || 'hc-s-mute') : 'hc-s-mute');
          chip.textContent = c.fmt === 'label' ? `[${v}]` : v;
          td.appendChild(chip);
        }
      } else if (c.fmt === 'status') {
        const chip = document.createElement('span');
        chip.className = 'hc-chip ' + (hc.statusTone[v] || 'hc-s-mute');
        chip.textContent = (hc.statusMark[v] || '') + (hc.statusText[v] || String(v));
        td.appendChild(chip);
      } else if (c.fmt === 'sev') {
        td.textContent = hc.sevText[v] || String(v);
      } else if (c.fmt === 'okb') {
        const chip = document.createElement('span');
        chip.className = 'hc-chip ' + (v ? 'hc-s-ok' : 'hc-s-bad');
        chip.textContent = v ? '✓ 통과' : '✕ 실패';
        td.appendChild(chip);
      } else if ((c.fmt === 'ndv' || c.fmt === 'ndsign') && typeof v === 'number') {
        // 소수 자리는 행이 정한다(nd). 변화 열은 부호를 붙이고, 색은 행의 tone(good, bad, flat)을 따른다
        const nd = Number.isInteger(r.nd) ? r.nd : 1;
        td.textContent = (c.fmt === 'ndsign' && v > 0 ? '+' : '') + d3.format(',.' + nd + 'f')(v);
        if (c.fmt === 'ndsign') td.classList.add(r.tone === 'good' ? 'hc-up' : r.tone === 'bad' ? 'hc-down' : 'hc-flat');
      } else if (v === null || v === undefined || v === '') {
        td.textContent = '—';
      } else {
        td.textContent = (hc.fmt[c.fmt] || hc.fmt.text)(v);
      }
      tr.appendChild(td);
    });
    tb.appendChild(tr);
  });
});

// ---------------------------------------------------------------- 행이 많은 표 12개(가로 막대)
dash.draw('db_chart', (el) => {
  const d = dash.data('db_tables');
  hc.settle(el, d.status);
  if (d.status !== 'ok') { el.textContent = d.status === 'error' ? '표 크기를 읽지 못했다.' : ''; return; }
  el.replaceChildren();
  const rows = d.data.slice().sort((a, b) => b.rows - a.rows).slice(0, 12);
  const W = Math.max(320, el.clientWidth);
  const band = 26;
  const m = { t: 6, r: 78, b: 28, l: 24 };
  const H = m.t + m.b + rows.length * band;
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H)
    .attr('role', 'img').attr('aria-label', '행이 많은 로컬 DB 표 12개의 행 수 막대 그래프');
  // 왼쪽 여백: 가장 긴 이름을 실제로 그려서 잰다
  const probe = svg.append('g');
  let widest = 0;
  rows.forEach((r) => { const t = probe.append('text').text(r.label || r.table); widest = Math.max(widest, t.node().getComputedTextLength()); });
  probe.remove();
  m.l = Math.min(Math.ceil(widest) + 14, Math.floor(W * 0.5));
  const x = d3.scaleLinear().domain([0, d3.max(rows, (r) => r.rows)]).nice().range([m.l, W - m.r]);
  const y = d3.scaleBand().domain(rows.map((r) => r.table)).range([m.t, H - m.b]).paddingInner(0.3);
  svg.append('g').attr('class', 'hc-grid').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).ticks(5).tickSize(-(H - m.t - m.b)).tickFormat(''));
  svg.append('g').attr('class', 'hc-axis').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).ticks(5).tickFormat(d3.format('~s')));
  svg.append('g').selectAll('text').data(rows).join('text')
    .attr('x', m.l - 8).attr('y', (r) => y(r.table) + y.bandwidth() / 2).attr('dy', '0.35em').attr('text-anchor', 'end')
    .text((r) => r.label || r.table);
  svg.append('g').selectAll('rect').data(rows).join('rect')
    .attr('x', m.l).attr('y', (r) => y(r.table)).attr('height', y.bandwidth()).attr('width', (r) => Math.max(1, x(r.rows) - m.l))
    .attr('rx', 2).style('fill', dash.colors[0]);
  svg.append('g').selectAll('text').data(rows).join('text')
    .attr('x', (r) => x(r.rows) + 6).attr('y', (r) => y(r.table) + y.bandwidth() / 2).attr('dy', '0.35em')
    .style('font-variant-numeric', 'tabular-nums').text((r) => hc.fmt.n0(r.rows));
  const tip = document.createElement('div');
  tip.className = 'hc-tip';
  tip.hidden = true;
  el.appendChild(tip);
  svg.append('g').selectAll('rect').data(rows).join('rect')
    .attr('x', 0).attr('width', W).attr('y', (r) => y(r.table) - 2).attr('height', y.bandwidth() + 4).attr('fill', 'transparent')
    .on('pointerenter pointermove', (event, r) => {
      tip.replaceChildren();
      const b = document.createElement('b');
      b.textContent = r.label || r.table;
      const p = document.createElement('div');
      p.className = 'hc-tip-sec';
      p.textContent = `${r.table} · ${hc.fmt.n0(r.rows)}행`;
      tip.append(b, p);
      tip.hidden = false;
      const [px, py] = d3.pointer(event, el);
      tip.style.left = Math.max(0, Math.min(px + 12, el.clientWidth - tip.offsetWidth)) + 'px';
      tip.style.top = Math.max(0, py - tip.offsetHeight - 10) + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; });
});

// ---------------------------------------------------------------- 문항 표
dash.draw('q_count', (el) => {
  const q = dash.data('questions');
  el.textContent = q.status === 'ok' ? `${hc.visible().length} / ${q.data.length}문항` : '—';
});

hc.visible = () => {
  const q = dash.data('questions');
  const c = dash.data('q_compare');
  if (q.status !== 'ok') return [];
  const cmp = new Map(c.status === 'ok' ? c.data.map((r) => [r.id, r]) : []);
  const val = (id) => (document.getElementById(id) || {}).value || '';
  const cat = val('f-cat');
  const diff = val('f-diff');
  const split = val('f-split');
  const bandF = val('f-band');
  const rows = q.data.map((r) => ({ ...r, ...(cmp.get(r.id) || { base: null, latest: null, delta: null }) })).filter((r) => {
    if (cat && r.category !== cat) return false;
    if (diff && String(r.difficulty) !== diff) return false;
    if (split && r.split !== split) return false;
    if (bandF === 'none' && r.latest !== null) return false;
    if (bandF === 'low' && !(r.latest !== null && r.latest < 40)) return false;
    if (bandF === 'mid' && !(r.latest !== null && r.latest >= 40 && r.latest < 70)) return false;
    if (bandF === 'high' && !(r.latest !== null && r.latest >= 70)) return false;
    return true;
  });
  const { sort, dir } = hc.ui;
  rows.sort((a, b) => {
    const x = a[sort];
    const y = b[sort];
    if (x === y) return a.id < b.id ? -1 : 1;
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (x < y ? -1 : 1) * dir;
  });
  return rows;
};

dash.draw('question_rows', (tb) => {
  tb.replaceChildren();
  const q = dash.data('questions');
  if (q.status !== 'ok') return;
  const ck = dash.data('checks');
  const cr = dash.data('check_results');
  const sc = dash.data('scores');
  const rn = dash.data('runs');
  const runs = rn.status === 'ok' ? rn.data : [];
  hc.visible().forEach((r) => {
    const tr = document.createElement('tr');
    tr.dataset.key = r.id;
    tr.className = 'hc-row' + (hc.ui.open === r.id ? ' hc-open' : '');
    tr.tabIndex = 0;
    tr.setAttribute('aria-expanded', hc.ui.open === r.id ? 'true' : 'false');
    const td = (txt, cls) => { const c = document.createElement('td'); c.textContent = txt; if (cls) c.className = cls; tr.appendChild(c); return c; };
    td(r.id, 'hc-key');
    td(r.category + (r.category_full !== r.category ? ` (${String(r.category_full).split(':')[1] || ''})` : ''), 'hc-key');
    td(String(r.difficulty), 'hc-num');
    td(r.split, 'hc-key');
    td(r.question, 'hc-q');
    td(r.needs || '—', 'hc-needs');
    td(hc.f1(r.base), 'hc-num');
    td(hc.f1(r.latest), 'hc-num');
    td(hc.sign(r.delta), 'hc-num ' + hc.tone(r.delta));
    const toggle = () => { hc.ui.open = hc.ui.open === r.id ? null : r.id; dash.draw('question_rows'); };
    tr.addEventListener('click', toggle);
    tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    tb.appendChild(tr);
    if (hc.ui.open !== r.id) return;

    // 펼친 상세
    const dr = document.createElement('tr');
    dr.className = 'hc-detail';
    const cell = document.createElement('td');
    cell.colSpan = 9;
    dr.appendChild(cell);
    const grid = document.createElement('div');
    grid.className = 'hc-detail-grid';
    cell.appendChild(grid);
    const box = (title) => { const b = document.createElement('div'); const h = document.createElement('h4'); h.textContent = title; b.appendChild(h); grid.appendChild(b); return b; };
    const para = (parent, txt, cls) => { const p = document.createElement('p'); p.textContent = txt; if (cls) p.className = cls; parent.appendChild(p); return p; };

    const info = box('문항 정보');
    para(info, `합성 상태: ${r.state || '—'}`);
    para(info, `예상 공백: ${hc.gaps[r.expected_gap] || r.expected_gap || '—'}`);
    para(info, `출처 태그: ${r.source || '—'} · 검증 항목 ${r.n_checks}개`);
    para(info, `필요 도구: ${r.needs || '없음'}`, 'hc-muted');

    const mine = ck.status === 'ok' ? ck.data.filter((c) => c.qid === r.id) : [];
    const res = cr.status === 'ok' ? cr.data.filter((c) => c.qid === r.id) : [];
    const runTags = runs.filter((x) => res.some((c) => c.tag === x.tag)).map((x) => x.tag).slice(-6);
    const ids = [...mine.map((c) => c.check_id), ...[...new Set(res.map((c) => c.check_id))].filter((id) => !mine.some((c) => c.check_id === id))];
    const tbox = box('검증 항목과 실행별 판정');
    if (!runTags.length) para(tbox, '이 문항을 채점한 실행이 아직 없다.', 'hc-muted');
    const t = document.createElement('table');
    t.className = 'hc-table';
    const head = document.createElement('tr');
    ['항목', ...runTags].forEach((h) => { const th = document.createElement('th'); th.textContent = h; head.appendChild(th); });
    const thead = document.createElement('thead');
    thead.appendChild(head);
    t.appendChild(thead);
    const body = document.createElement('tbody');
    const autoDesc = { needs_tools: '자동: 필요 도구를 불렀는가', gate_rule: '자동: 선행이 막힌 퀘스트를 선행 언급 없이 권하지 않는가' };
    ids.forEach((id) => {
      const c = mine.find((x) => x.check_id === id);
      const row = document.createElement('tr');
      const d0 = document.createElement('td');
      const nm = document.createElement('div');
      nm.textContent = c ? c.desc : (autoDesc[id] || id);
      const sub = document.createElement('div');
      sub.className = 'hc-muted';
      sub.textContent = `${id} · ${c ? (hc.types[c.type] || c.type) : '자동 항목'}`;
      d0.append(nm, sub);
      row.appendChild(d0);
      runTags.forEach((tag) => {
        const v = (res.find((x) => x.tag === tag && x.check_id === id) || {}).verdict;
        const d1 = document.createElement('td');
        const chip = document.createElement('span');
        chip.className = 'hc-chip hc-v-' + (['pass', 'fail', 'unclear'].includes(v) ? v : 'none');
        chip.textContent = { pass: '통과', fail: '실패', unclear: '판단 불가' }[v] || (v ? '심사 오류' : '—');
        d1.appendChild(chip);
        row.appendChild(d1);
      });
      body.appendChild(row);
    });
    if (runTags.length) {
      const tot = document.createElement('tr');
      const d0 = document.createElement('td');
      d0.textContent = 'acc (총점, C·G·F·L·K)';
      tot.appendChild(d0);
      runTags.forEach((tag) => {
        const s = sc.status === 'ok' ? sc.data.find((x) => x.tag === tag && x.qid === r.id) : null;
        const d1 = document.createElement('td');
        d1.className = 'hc-num';
        const p = (k) => (s && s[k] !== null && s[k] !== undefined ? Math.round(s[k] * 100) : '–');
        d1.textContent = s ? `${hc.f1(s.acc)}${s.failed_run ? ' (오류)' : ''}` : '—';
        const sub = document.createElement('div');
        sub.className = 'hc-muted';
        sub.textContent = s ? `(${hc.f1(s.total)}, ${p('C')}·${p('G')}·${p('F')}·${p('L')}·${p('K')})` : '';
        d1.appendChild(sub);
        tot.appendChild(d1);
      });
      body.appendChild(tot);
    }
    t.appendChild(body);
    const wrap = document.createElement('div');
    wrap.className = 'hc-scroll';
    wrap.appendChild(t);
    tbox.appendChild(wrap);
    tb.appendChild(dr);
  });
});

// 필터와 정렬: 리스너는 그리기 밖에서 듣기만 하고, 다시 그리기를 부른다
document.querySelectorAll('#f-cat, #f-diff, #f-split, #f-band').forEach((sel) => {
  sel.addEventListener('change', () => { dash.draw('question_rows'); dash.draw('q_count'); });
});
document.querySelectorAll('#question-table th[data-sort]').forEach((th) => {
  th.tabIndex = 0;
  const go = () => {
    const k = th.dataset.sort;
    hc.ui.dir = hc.ui.sort === k ? -hc.ui.dir : (['base', 'latest', 'delta'].includes(k) ? -1 : 1);
    hc.ui.sort = k;
    document.querySelectorAll('#question-table th[data-sort]').forEach((o) => {
      o.classList.toggle('hc-asc', o === th && hc.ui.dir === 1);
      o.classList.toggle('hc-desc', o === th && hc.ui.dir === -1);
    });
    dash.draw('question_rows');
  };
  th.addEventListener('click', go);
  th.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
});
document.querySelectorAll('#question-table th[data-sort="id"]').forEach((th) => th.classList.add('hc-asc'));
