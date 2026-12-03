/* 역량 질문 힐클라임: 데이터 파일 하나(eval_artifact_export.py 산출물)의 표 7개를 읽어 그린다. */

// ---------------------------------------------------------------- 데이터셋(같은 파일의 표 하나씩)
dash.loader('info', { description: '내보내기 파일의 info 표(갱신 시각, 세트 해시, 기준선 tag)', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.info;
  if (!t) throw new Error('내보내기 파일에 info 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('questions', { description: '내보내기 파일의 questions 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.questions;
  if (!t) throw new Error('내보내기 파일에 questions 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('checks', { description: '내보내기 파일의 checks 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.checks;
  if (!t) throw new Error('내보내기 파일에 checks 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('runs', { description: '내보내기 파일의 runs 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.runs;
  if (!t) throw new Error('내보내기 파일에 runs 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('groups', { description: '내보내기 파일의 groups 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.groups;
  if (!t) throw new Error('내보내기 파일에 groups 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('scores', { description: '내보내기 파일의 scores 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.scores;
  if (!t) throw new Error('내보내기 파일에 scores 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });
dash.loader('check_results', { description: '내보내기 파일의 check_results 표', fn: ({ answer }) => {
  const t = answer && answer.tables && answer.tables.check_results;
  if (!t) throw new Error('내보내기 파일에 check_results 표가 없다');
  return { columns: t.columns, data: t.rows, meta: answer.meta || [] };
} });

// ---------------------------------------------------------------- 계산
dash.calc('summary', {
  inputs: ['runs', 'info'],
  title: '요약 수치',
  description: '비교 가능한 전체·분할 실행 중 최고 dev/holdout 평균과 기준선 대비 변화, 실행 횟수, 채택 수, 누적 비용과 시간',
  fn: (runs, info) => {
    const baseTag = (info[0] || {}).baseline;
    const base = runs.find((r) => r.tag === baseTag) || {};
    const usable = runs.filter((r) => r.comparable && r.scope !== 'ids' && r.scope !== 'category');
    const best = (k) => {
      const v = usable.map((r) => r[k]).filter((x) => x !== null && x !== undefined);
      return v.length ? Math.max(...v) : null;
    };
    const diff = (a, b) => (a === null || b === null || b === undefined ? null : Math.round((a - b) * 10) / 10);
    const bestDev = best('dev');
    const bestHo = best('holdout');
    const usd = runs.reduce((s, r) => s + (r.answer_usd || 0) + (r.judge_usd || 0), 0);
    const sec = runs.reduce((s, r) => s + (r.wall_s || 0), 0);
    const adopted = new Set(runs.filter((r) => r.decision === '채택').map((r) => r.group));
    return [{
      key: 'all', base_dev: base.dev ?? null, base_holdout: base.holdout ?? null,
      best_dev: bestDev, best_holdout: bestHo, d_dev: diff(bestDev, base.dev ?? null), d_holdout: diff(bestHo, base.holdout ?? null),
      n_runs: runs.length, n_adopted: adopted.size, total_usd: Math.round(usd * 100) / 100, total_min: Math.round(sec / 6) / 10,
    }];
  },
});

dash.calc('run_delta', {
  inputs: ['runs', 'info'],
  title: '실행별 기준선 대비 변화',
  description: '실행마다 dev/holdout 평균에서 기준선 실행의 값을 뺀 차이와 답+심사 비용',
  fn: (runs, info) => {
    const baseTag = (info[0] || {}).baseline;
    const base = runs.find((r) => r.tag === baseTag) || {};
    const diff = (a, b) => (a === null || a === undefined || b === null || b === undefined ? null : Math.round((a - b) * 10) / 10);
    return runs.map((r) => ({
      tag: r.tag, d_dev: diff(r.dev, base.dev), d_holdout: diff(r.holdout, base.holdout),
      cost_usd: Math.round(((r.answer_usd || 0) + (r.judge_usd || 0)) * 100) / 100,
    }));
  },
});

dash.calc('q_compare', {
  inputs: ['questions', 'scores', 'runs', 'info'],
  title: '문항별 기준선과 최신 점수',
  description: '문항마다 기준선 실행의 점수(없으면 그 문항이 들어간 첫 실행)와 그 문항이 들어간 가장 최근 비교 가능 실행의 점수, 그 차이',
  fn: (questions, scores, runs, info) => {
    const baseTag = (info[0] || {}).baseline;
    const seq = new Map(runs.filter((r) => r.comparable).map((r) => [r.tag, r.seq]));
    const byQ = new Map();
    scores.forEach((s) => {
      if (s.total === null || s.total === undefined || !seq.has(s.tag)) return;
      if (!byQ.has(s.qid)) byQ.set(s.qid, []);
      byQ.get(s.qid).push(s);
    });
    return questions.map((q) => {
      const ss = (byQ.get(q.id) || []).sort((a, b) => seq.get(a.tag) - seq.get(b.tag));
      const b = ss.find((s) => s.tag === baseTag) || ss[0] || null;
      const l = ss.length ? ss[ss.length - 1] : null;
      return {
        id: q.id, base: b ? b.total : null, latest: l ? l.total : null, latest_tag: l ? l.tag : null,
        delta: b && l ? Math.round((l.total - b.total) * 10) / 10 : null,
      };
    });
  },
});

dash.calc('cat_compare', {
  inputs: ['groups', 'runs', 'info'],
  title: '범주별 기준선과 최신 평균',
  description: '범주마다 기준선 실행의 평균과, 그 범주가 들어간 가장 최근 비교 가능 실행(일부 문항 실행 제외)의 평균',
  fn: (groups, runs, info) => {
    const baseTag = (info[0] || {}).baseline;
    const order = ['growth', 'quest', 'location', 'situation', 'profession', 'gear', 'reputation', 'other'];
    const ok = new Map(runs.filter((r) => r.comparable && r.scope !== 'ids' && r.scope !== 'category').map((r) => [r.tag, r.seq]));
    return order.map((c) => {
      const gs = groups.filter((g) => g.kind === 'category' && g.group === c && ok.has(g.tag) && g.mean !== null)
        .sort((a, b) => ok.get(a.tag) - ok.get(b.tag));
      const b = gs.find((g) => g.tag === baseTag) || null;
      const l = gs.length ? gs[gs.length - 1] : null;
      return {
        category: c, base: b ? b.mean : null, latest: l ? l.mean : null, latest_tag: l ? l.tag : null,
        delta: b && l ? Math.round((l.mean - b.mean) * 10) / 10 : null,
      };
    });
  },
});

dash.calc('parts_compare', {
  inputs: ['scores', 'runs', 'info'],
  title: '항목별 점수 분해 평균',
  description: 'C, G, F, L, K 각각의 문항 평균을 0~100으로 환산: 기준선 실행과, 문항 점수가 있는 가장 최근 비교 가능 실행',
  fn: (scores, runs, info) => {
    const baseTag = (info[0] || {}).baseline;
    const withScores = new Set(scores.map((s) => s.tag));
    const cand = runs.filter((r) => r.comparable && withScores.has(r.tag));
    const latestTag = cand.length ? cand[cand.length - 1].tag : null;
    const avg = (tag, p) => {
      const v = scores.filter((s) => s.tag === tag && s[p] !== null && s[p] !== undefined).map((s) => s[p]);
      return v.length ? Math.round((v.reduce((a, b) => a + b, 0) / v.length) * 1000) / 10 : null;
    };
    return ['C', 'G', 'F', 'L', 'K'].map((p) => {
      const b = baseTag ? avg(baseTag, p) : null;
      const l = latestTag ? avg(latestTag, p) : null;
      return { part: p, base: b, latest: l, latest_tag: latestTag, delta: b === null || l === null ? null : Math.round((l - b) * 10) / 10 };
    });
  },
});

// ---------------------------------------------------------------- 도우미
window.hc = {
  f1: (v) => (v === null || v === undefined ? '—' : Number(v).toFixed(1)),
  sign: (v) => (v === null || v === undefined ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '±') + Math.abs(v).toFixed(1)),
  tone: (v) => (v === null || v === undefined || Math.abs(v) < 0.05 ? 'hc-flat' : v > 0 ? 'hc-up' : 'hc-down'),
  status: (ids) => {
    const ss = ids.map((id) => dash.data(id).status);
    if (ss.every((s) => s === 'ok')) return 'ok';
    if (ss.some((s) => s === 'loading')) return 'loading';
    if (ss.some((s) => s === 'error' || s === 'missing')) return 'error';
    return 'wait';
  },
  settle: (el, st) => { if (st !== 'loading') el.classList.remove('dash-skeleton'); },
  cats: { growth: '성장', quest: '퀘스트', location: '위치', situation: '상황', profession: '전문기술', gear: '장비', reputation: '평판', other: '기타' },
  gaps: { data: 'data (데이터 부족)', harness: 'harness (도구·프롬프트 부족)', both: 'both (둘 다)', none: 'none (공백 없음 예상)' },
  types: {
    tool_call: '도구 호출', gate: '선행 조건', level_fit: '레벨 적합', faction_fit: '진영 적합', state_first: '상태 우선',
    provenance: '출처 표기', conflict: '충돌 처리', no_unsupported_claim: '지어내지 않기', clarify: '되묻기', scope: '범위',
    alias: '별칭', category: '범주', auto: '자동',
  },
  ui: { sort: 'id', dir: 1, open: null },
};

// 데이터 유무에 따라 빈 상태/본문 전환(그리기 밖에서는 hidden 만 바꾼다)
dash.onData(() => {
  const r = dash.data('runs');
  const i = dash.data('info');
  const loaded = r.status === 'ok' && i.status === 'ok';
  const has = loaded && r.data.length > 0;
  document.querySelectorAll('[data-when="data"]').forEach((el) => { el.hidden = !has; });
  document.querySelectorAll('[data-when="empty"]').forEach((el) => { el.hidden = !(loaded && !has); });
  const failed = ['runs', 'info', 'questions'].some((id) => ['error', 'missing'].includes(dash.data(id).status));
  document.querySelectorAll('#load-failed').forEach((el) => { el.hidden = !failed; });
});

// ---------------------------------------------------------------- 문장·카드 숫자
function drawValue(name, src, field, fmt, toneField) {
  dash.draw(name, (el) => {
    const d = dash.data(src);
    hc.settle(el, d.status);
    const row = d.status === 'ok' && Array.isArray(d.data) ? d.data[0] : null;
    const v = row ? row[field] : null;
    el.textContent = row ? fmt(v) : '—';
    if (toneField) { el.classList.remove('hc-up', 'hc-down', 'hc-flat'); el.classList.add(hc.tone(v)); }
  });
}
drawValue('t_base', 'info', 'baseline', (v) => v || '—');
drawValue('t_gen', 'info', 'generated_utc', (v) => (v ? String(v).slice(0, 16).replace('T', ' ') + ' UTC' : '—'));
drawValue('t_ddev', 'summary', 'd_dev', hc.sign, true);
drawValue('t_dho', 'summary', 'd_holdout', hc.sign, true);
drawValue('t_nruns', 'summary', 'n_runs', (v) => (v === null || v === undefined ? '—' : String(v)));
drawValue('k_dev', 'summary', 'best_dev', hc.f1);
drawValue('k_ho', 'summary', 'best_holdout', hc.f1);
drawValue('k_ddev', 'summary', 'd_dev', hc.sign, true);
drawValue('k_dho', 'summary', 'd_holdout', hc.sign, true);
drawValue('k_bdev', 'summary', 'base_dev', hc.f1);
drawValue('k_bho', 'summary', 'base_holdout', hc.f1);
drawValue('k_runs', 'summary', 'n_runs', (v) => (v === null || v === undefined ? '—' : String(v)));
drawValue('k_adopt', 'summary', 'n_adopted', (v) => (v === null || v === undefined ? '—' : String(v)));
drawValue('k_cost', 'summary', 'total_usd', (v) => (v === null || v === undefined ? '—' : '$' + Number(v).toFixed(2)));
drawValue('k_time', 'summary', 'total_min', hc.f1);
drawValue('parts_tag', 'parts_compare', 'latest_tag', (v) => v || '—');

['sw_dev', 'sw_ho', 'sw_base', 'sw_new'].forEach((n, i) => {
  dash.draw(n, (el) => {
    el.style.background = n === 'sw_base' ? 'var(--cds-chart-muted)' : n === 'sw_new' ? dash.colors[0] : dash.colors[i];
  });
});

// ---------------------------------------------------------------- 이력 그래프
dash.draw('history_chart', (el) => {
  const st = hc.status(['runs', 'run_delta', 'info']);
  hc.settle(el, st);
  if (st !== 'ok') { el.textContent = st === 'error' ? '이력을 읽지 못했다.' : '—'; return; }
  const delta = new Map(dash.data('run_delta').data.map((d) => [d.tag, d]));
  const baseTag = (dash.data('info').data[0] || {}).baseline;
  const runs = dash.data('runs').data.filter((r) => r.comparable && r.scope !== 'ids' && r.scope !== 'category'
    && (r.dev !== null || r.holdout !== null));
  el.replaceChildren();
  if (!runs.length) { el.textContent = '그릴 실행이 아직 없다.'; return; }
  const W = Math.max(280, el.clientWidth);
  const H = 280;
  const m = { t: 14, r: 16, b: 34, l: 36 };
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H)
    .attr('role', 'img').attr('aria-label', '실행별 dev와 holdout 평균 점수 꺾은선');
  const vals = runs.flatMap((r) => [r.dev, r.holdout]).filter((v) => v !== null);
  const lo = Math.max(0, Math.floor((d3.min(vals) - 5) / 10) * 10);
  const hi = Math.min(100, Math.ceil((d3.max(vals) + 5) / 10) * 10);
  const x = d3.scalePoint().domain(runs.map((r) => r.tag)).range([m.l, W - m.r]).padding(0.5);
  const y = d3.scaleLinear().domain([lo, hi]).range([H - m.b, m.t]);
  svg.append('g').attr('class', 'hc-grid').attr('transform', `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat(''));
  svg.append('g').attr('class', 'hc-axis').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5));
  const every = Math.max(1, Math.ceil(runs.length / Math.max(1, Math.floor((W - m.l - m.r) / 70))));
  svg.append('g').attr('class', 'hc-axis').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).tickValues(runs.map((r) => r.tag).filter((_, i) => i % every === 0)));
  const base = runs.find((r) => r.tag === baseTag);
  if (base && base.dev !== null) {
    svg.append('line').attr('class', 'hc-ref').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(base.dev)).attr('y2', y(base.dev));
  }
  const series = [{ k: 'dev', c: dash.colors[0], label: 'dev' }, { k: 'holdout', c: dash.colors[1], label: 'holdout' }];
  series.forEach((s) => {
    const pts = runs.filter((r) => r[s.k] !== null);
    svg.append('path').datum(pts).attr('fill', 'none').attr('stroke-width', 2).style('stroke', s.c)
      .attr('d', d3.line().x((r) => x(r.tag)).y((r) => y(r[s.k])));
    svg.append('g').selectAll('circle.pt').data(pts).join('circle').attr('class', 'pt')
      .attr('cx', (r) => x(r.tag)).attr('cy', (r) => y(r[s.k])).attr('r', 4).style('fill', s.c);
    svg.append('g').selectAll('circle.ring').data(pts.filter((r) => r.decision === '채택')).join('circle')
      .attr('cx', (r) => x(r.tag)).attr('cy', (r) => y(r[s.k])).attr('r', 8).attr('fill', 'none').attr('stroke-width', 1.5)
      .style('stroke', 'var(--color-fg)');
  });
  const tip = document.createElement('div');
  tip.className = 'hc-tip';
  tip.hidden = true;
  el.appendChild(tip);
  const show = (event, r) => {
    const d = delta.get(r.tag) || {};
    const line = (k, txt) => { const p = document.createElement('div'); if (k) p.className = k; p.textContent = txt; tip.appendChild(p); };
    tip.replaceChildren();
    const b = document.createElement('b');
    b.textContent = `${r.tag}  ${r.decision || ''}`;
    tip.appendChild(b);
    line('', r.note || '(개선 내용 없음)');
    line('hc-tip-sec', `dev ${hc.f1(r.dev)} (${hc.sign(d.d_dev)}) · holdout ${hc.f1(r.holdout)} (${hc.sign(d.d_holdout)})`);
    if (r.decision_reason) line('hc-tip-sec', r.decision_reason);
    line('hc-tip-sec', `${String(r.utc || '').slice(0, 16).replace('T', ' ')} · ${r.commit || ''}${r.dirty ? '*' : ''} · $${(d.cost_usd ?? 0).toFixed(2)}`);
    tip.hidden = false;
    const [px, py] = d3.pointer(event, el);
    const tw = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(px + 12, el.clientWidth - tw)) + 'px';
    tip.style.top = Math.max(0, py - tip.offsetHeight - 10) + 'px';
  };
  svg.append('g').selectAll('rect').data(runs).join('rect')
    .attr('x', (r) => x(r.tag) - x.step() / 2).attr('width', x.step()).attr('y', m.t).attr('height', H - m.t - m.b)
    .attr('fill', 'transparent')
    .on('pointerenter pointermove', show).on('pointerleave', () => { tip.hidden = true; });
});

// ---------------------------------------------------------------- 이력 표
dash.draw('history_rows', (tb) => {
  const st = hc.status(['runs', 'run_delta']);
  tb.replaceChildren();
  if (st !== 'ok') return;
  const delta = new Map(dash.data('run_delta').data.map((d) => [d.tag, d]));
  const scope = { all: '전체', dev: 'dev', holdout: 'holdout', ids: '일부 문항', category: '일부 범주' };
  dash.data('runs').data.slice().reverse().forEach((r) => {
    const d = delta.get(r.tag) || {};
    const tr = document.createElement('tr');
    tr.dataset.key = r.tag;
    const td = (txt, cls) => { const c = document.createElement('td'); c.textContent = txt; if (cls) c.className = cls; tr.appendChild(c); return c; };
    td(String(r.seq), 'hc-num');
    td(r.tag + (r.comparable ? '' : ' ≠'));
    td(String(r.utc || '').slice(0, 16).replace('T', ' '));
    td((r.commit || '—') + (r.dirty ? '*' : ''));
    td(r.note || '—', 'hc-note');
    td(scope[r.scope] || r.scope);
    td(hc.f1(r.dev), 'hc-num');
    td(hc.f1(r.holdout), 'hc-num');
    td(hc.sign(d.d_dev), 'hc-num ' + hc.tone(d.d_dev));
    td(hc.sign(d.d_holdout), 'hc-num ' + hc.tone(d.d_holdout));
    td(d.cost_usd === undefined ? '—' : Number(d.cost_usd).toFixed(2), 'hc-num');
    td(r.wall_s === null || r.wall_s === undefined ? '—' : String(r.wall_s), 'hc-num');
    const dc = td(r.decision || '—', 'hc-dec ' + ({ 채택: 'hc-dec-ok', 보류: 'hc-dec-hold', '판정 대기': 'hc-dec-wait' }[r.decision] || ''));
    if (r.decision_reason) dc.title = r.decision_reason;
    tb.appendChild(tr);
  });
});

// ---------------------------------------------------------------- 범주 막대
dash.draw('category_chart', (el) => {
  const d = dash.data('cat_compare');
  hc.settle(el, d.status);
  if (d.status !== 'ok') { el.textContent = d.status === 'loading' ? '' : '범주 점수를 읽지 못했다.'; return; }
  el.replaceChildren();
  const rows = d.data;
  const W = Math.max(280, el.clientWidth);
  const band = 34;
  const m = { t: 6, r: 64, b: 24, l: 76 };
  const H = m.t + m.b + rows.length * band;
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H)
    .attr('role', 'img').attr('aria-label', '범주별 기준선과 최신 평균 점수 막대');
  const x = d3.scaleLinear().domain([0, 100]).range([m.l, W - m.r]);
  const y = d3.scaleBand().domain(rows.map((r) => r.category)).range([m.t, H - m.b]).paddingInner(0.25);
  svg.append('g').attr('class', 'hc-grid').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).ticks(5).tickSize(-(H - m.t - m.b)).tickFormat(''));
  svg.append('g').attr('class', 'hc-axis').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(5));
  svg.append('g').selectAll('text').data(rows).join('text')
    .attr('x', m.l - 6).attr('y', (r) => y(r.category) + y.bandwidth() / 2).attr('dy', '0.35em').attr('text-anchor', 'end')
    .text((r) => hc.cats[r.category] || r.category);
  const h = y.bandwidth() / 2;
  svg.append('g').selectAll('rect').data(rows.filter((r) => r.base !== null)).join('rect')
    .attr('x', m.l).attr('y', (r) => y(r.category)).attr('height', h - 1).attr('width', (r) => x(r.base) - m.l)
    .style('fill', 'var(--cds-chart-muted)');
  svg.append('g').selectAll('rect').data(rows.filter((r) => r.latest !== null)).join('rect')
    .attr('x', m.l).attr('y', (r) => y(r.category) + h).attr('height', h - 1).attr('width', (r) => x(r.latest) - m.l)
    .style('fill', dash.colors[0]);
  svg.append('g').selectAll('text').data(rows).join('text')
    .attr('x', (r) => x(Math.max(r.base ?? 0, r.latest ?? 0)) + 6).attr('y', (r) => y(r.category) + y.bandwidth() / 2).attr('dy', '0.35em')
    .text((r) => (r.base === null && r.latest === null ? '측정 없음' : `${hc.f1(r.latest)} (${hc.sign(r.delta)})`));
});

// ---------------------------------------------------------------- 항목별 분해 표
['part_base', 'part_latest', 'part_delta'].forEach((name) => {
  dash.draw(name, (el) => {
    const d = dash.data('parts_compare');
    const tr = el.closest('tr');
    const row = d.status === 'ok' && tr ? d.data.find((r) => r.part === tr.dataset.key) : null;
    const field = name.slice(5);
    const v = row ? row[field] : null;
    el.textContent = field === 'delta' ? hc.sign(v) : hc.f1(v);
    if (field === 'delta') { el.classList.remove('hc-up', 'hc-down', 'hc-flat'); el.classList.add(hc.tone(v)); }
  });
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
    td(r.id);
    td(r.category + (r.category_full !== r.category ? ` (${String(r.category_full).split(':')[1] || ''})` : ''));
    td(String(r.difficulty), 'hc-num');
    td(r.split);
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
      d0.textContent = '총점 (C·G·F·L·K)';
      tot.appendChild(d0);
      runTags.forEach((tag) => {
        const s = sc.status === 'ok' ? sc.data.find((x) => x.tag === tag && x.qid === r.id) : null;
        const d1 = document.createElement('td');
        d1.className = 'hc-num';
        const p = (k) => (s && s[k] !== null && s[k] !== undefined ? Math.round(s[k] * 100) : '–');
        d1.textContent = s ? `${hc.f1(s.total)}${s.failed_run ? ' (오류)' : ''}` : '—';
        const sub = document.createElement('div');
        sub.className = 'hc-muted';
        sub.textContent = s ? `${p('C')}·${p('G')}·${p('F')}·${p('L')}·${p('K')}` : '';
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
