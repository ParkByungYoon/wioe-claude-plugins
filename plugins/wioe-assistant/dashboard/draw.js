(function () {
  const won = window.W.won, num = window.W.num;
  const ready = (id) => dash.data(id);
  function cell(name, id, pick, field, fmt) {
    dash.draw(name, (el) => {
      const d = ready(id);
      el.classList.toggle('dash-skeleton', d.status === 'loading');
      if (d.status !== 'ok') { el.textContent = d.status === 'error' ? '불러오지 못함' : '—'; return; }
      const row = pick(d.data);
      const v = row ? row[field] : null;
      el.textContent = v === null || v === undefined || v === '' ? '—' : fmt(v);
    });
  }
  const total = (rows) => rows.find((r) => r['목표그룹'] === '전체');
  const latest = (rows) => rows.find((r) => r['구분'] === '최근 기록일');
  const first = (rows) => rows[0];
  const pct = (v) => num(v, 1);
  cell('lede_amt', 'month_channels', total, '주문금액', won);
  cell('lede_rate', 'month_channels', total, '달성률(%)', pct);
  cell('kpi_amt', 'month_channels', total, '주문금액', won);
  cell('kpi_target', 'month_channels', total, '목표', won);
  cell('kpi_rate', 'month_channels', total, '달성률(%)', pct);
  cell('kpi_asof', 'month_channels', total, '기준일', String);
  cell('kpi_pace', 'month_channels', total, '필요일평균', won);
  cell('kpi_remain', 'month_channels', total, '남은일수', (v) => num(v));
  cell('kpi_net', 'month_channels', total, '순매출', won);
  cell('kpi_cancel', 'month_channels', total, '취소금액', won);
  cell('kpi_return', 'month_channels', total, '반품금액', won);
  cell('kpi_day', 'latest_day', latest, '금액', won);
  cell('kpi_day_date', 'latest_day', latest, '일자', String);
  cell('kpi_day_chg', 'latest_day', latest, '전주 대비(%)', (v) => (v > 0 ? '+' : '') + num(v, 1));
  cell('last_import', 'imports', first, '일시', String);
  cell('check_count', 'check_summary', first, '건수', (v) => num(v));
  cell('inv_n', 'inv_summary', first, '상품수', (v) => num(v));
  cell('inv_stock', 'inv_summary', first, '현재고합계', (v) => num(v));
  cell('inv_low', 'inv_summary', first, '부족상품수', (v) => num(v));
  dash.draw('low_n', (el) => { el.textContent = String(window.W.LOW); });
  dash.draw('low_n2', (el) => { el.textContent = String(window.W.LOW); });

  function monthOf() {
    const m = ready('months');
    return dash.params().month || (m.status === 'ok' && m.data[0] ? m.data[0]['년월'] : '');
  }
  const ymLabel = (ym) => ym ? `${ym.slice(0, 4)}년 ${Number(ym.slice(5, 7))}월` : '—';
  dash.draw('lede_month', (el) => { el.textContent = ymLabel(monthOf()); });
  dash.draw('top_month', (el) => { el.textContent = ymLabel(monthOf()); });

  function select(name, id, allLabel, key, param) {
    dash.draw(name, (sel) => {
      const d = ready(id);
      const rows = d.status === 'ok' ? d.data : [];
      const vals = [...new Set(rows.map((r) => r[key]))];
      const opts = vals.map((v) => new Option(v, v));
      if (allLabel) opts.unshift(new Option(allLabel, ''));
      sel.replaceChildren(...opts);
      const cur = dash.params()[param];
      sel.value = cur ?? (allLabel ? '' : (vals[0] || ''));
      sel.onchange = () => dash.setParams({ [param]: sel.value || null });
    });
  }
  select('month_sel', 'months', null, '년월', 'month');
  select('ch_sel', 'channels', '전체 판매처', '판매처', 'ch');
  select('season_sel', 'seasons', '전체 시즌', '시즌', 'season');
  select('chk_sel', 'checks', '전체 구분', '구분', 'chk');

  function datalist(name, id, key) {
    dash.draw(name, (el) => {
      const d = ready(id);
      const vals = d.status === 'ok' ? [...new Set(d.data.map((r) => r[key]))].sort() : [];
      el.replaceChildren(...vals.map((v) => { const o = document.createElement('option'); o.value = v; return o; }));
    });
  }
  datalist('prod_list', 'inventory', '상품명');
  datalist('season_list', 'seasons', '시즌');

  function bars(name, id, xKey, yKey, xFmt) {
    dash.draw(name, (el) => {
      const d = ready(id);
      el.replaceChildren();
      el.classList.toggle('dash-skeleton', d.status === 'loading');
      if (d.status !== 'ok') { if (d.status === 'error') { const p = document.createElement('p'); p.className = 'w-note'; p.textContent = '차트 데이터를 불러오지 못했어요.'; el.append(p); } return; }
      const rows = d.data;
      if (!rows.length) { const p = document.createElement('p'); p.className = 'w-note'; p.textContent = '이 조건에 해당하는 기록이 없어요.'; el.append(p); return; }
      const W0 = Math.max(280, el.clientWidth), H = 220;
      const svg = d3.select(el).append('svg').attr('width', W0).attr('height', H).attr('role', 'img').attr('aria-label', '기간별 주문금액 막대 차트');
      const y = d3.scaleLinear().domain([0, d3.max(rows, (r) => r[yKey]) || 1]).nice().range([H - 26, 8]);
      const yFmt = (v) => v >= 10000 ? `${(v / 10000).toLocaleString('ko-KR')}만` : v.toLocaleString('ko-KR');
      const probe = svg.append('text').text(yFmt(y.domain()[1]));
      const ml = Math.ceil(probe.node().getComputedTextLength()) + 10; probe.remove();
      const x = d3.scaleBand().domain(rows.map((r) => r[xKey])).range([ml, W0 - 6]).padding(0.2);
      svg.append('g').attr('transform', `translate(${ml},0)`).call(d3.axisLeft(y).ticks(4).tickFormat(yFmt).tickSize(-(W0 - ml - 6))).call((g) => { g.select('.domain').remove(); g.selectAll('line').style('stroke', 'var(--cds-chart-grid)'); });
      const every = Math.ceil(rows.length / Math.max(2, Math.floor((W0 - ml) / 64)));
      svg.append('g').attr('transform', `translate(0,${H - 26})`).call(d3.axisBottom(x).tickValues(rows.map((r) => r[xKey]).filter((_, i) => i % every === 0)).tickFormat(xFmt).tickSize(0).tickPadding(8)).call((g) => g.select('.domain').style('stroke', 'var(--cds-chart-axis)'));
      const tip = document.createElement('div'); tip.className = 'w-tip'; tip.hidden = true; el.append(tip);
      svg.append('g').selectAll('rect').data(rows).join('rect')
        .attr('x', (r) => x(r[xKey])).attr('width', x.bandwidth()).attr('y', (r) => y(r[yKey])).attr('height', (r) => y(0) - y(r[yKey])).attr('rx', 2)
        .style('fill', dash.colors[0])
        .on('mousemove', (ev, r) => { tip.hidden = false; tip.textContent = `${r[xKey]} · ${won(r[yKey])}원`; const b = el.getBoundingClientRect(); let lx = ev.clientX - b.left + 10; if (lx > W0 - 160) lx -= 170; tip.style.left = lx + 'px'; tip.style.top = (ev.clientY - b.top - 30) + 'px'; })
        .on('mouseleave', () => { tip.hidden = true; });
    });
  }
  bars('daily_chart', 'daily', '일자', '금액', (v) => `${Number(v.slice(8, 10))}일`);
  bars('trend_chart', 'trend', '기간', '금액', (v) => v.length === 10 ? v.slice(5) : v.length === 7 ? `${v.slice(2, 4)}.${v.slice(5)}` : v.replace(/^\d{4}-\d{2} /, ''));

  dash.draw('ach_bars', (el) => {
    const d = ready('month_channels');
    el.replaceChildren();
    if (d.status !== 'ok') { if (d.status === 'error') el.textContent = '불러오지 못했어요.'; return; }
    for (const r of d.data.filter((x) => x['목표그룹'] !== '전체')) {
      const row = document.createElement('div'); row.className = 'w-ach'; row.dataset.key = r['목표그룹'];
      const a = document.createElement('span'); a.textContent = r['목표그룹'];
      const tr = document.createElement('div'); tr.className = 'w-track';
      const f = document.createElement('div'); f.className = 'w-fill';
      const rate = r['달성률(%)'];
      f.style.width = (rate == null ? 0 : Math.min(100, rate)) + '%';
      f.style.background = rate != null && rate >= 100 ? 'var(--color-ok)' : dash.colors[0];
      tr.append(f);
      const v = document.createElement('span'); v.className = 'w-muted'; v.style.textAlign = 'right';
      v.textContent = `${won(r['주문금액'])}원` + (rate == null ? ' · 목표 없음' : ` · ${num(rate, 1)}%`);
      row.append(a, tr, v); el.append(row);
    }
  });

  function table(name, id, cols, opt = {}) {
    dash.draw(name, (tb) => {
      const d = ready(id);
      tb.replaceChildren();
      const msg = (t) => { const tr = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = cols.length + (opt.del ? 1 : 0); td.className = 'w-muted'; td.textContent = t; tr.append(td); tb.append(tr); };
      if (d.status === 'loading') return msg('불러오는 중…');
      if (d.status !== 'ok') return msg(d.status === 'error' ? '불러오지 못했어요.' : '—');
      let rows = d.data;
      if (opt.filter) rows = rows.filter(opt.filter);
      if (!rows.length) return msg(opt.empty || '기록이 없어요.');
      for (const r of rows) {
        const tr = document.createElement('tr');
        if (opt.key) tr.dataset.key = String(r[opt.key]);
        if (opt.total && opt.total(r)) tr.className = 'is-total';
        for (const [k, f, right] of cols) {
          const td = document.createElement('td'); if (right) td.className = 'r';
          const v = r[k];
          td.textContent = v === null || v === undefined || v === '' ? '—' : (f ? f(v) : String(v));
          if (opt.tone) { const t = opt.tone(k, r); if (t) td.classList.add(t); }
          tr.append(td);
        }
        if (opt.del) {
          const td = document.createElement('td');
          const b = document.createElement('button'); b.type = 'button'; b.className = 'w-x'; b.textContent = '삭제'; b.setAttribute('aria-label', '이 줄 삭제');
          b.onclick = () => window.W.removeRow(opt.del, r.id);
          td.append(b); tr.append(td);
        }
        tb.append(tr);
      }
    });
  }
  const W1 = (v) => won(v), N1 = (v) => num(v, 1), N0 = (v) => num(v);
  table('trend_table', 'trend', [['기간'], ['시작일'], ['수량', N0, 1], ['금액', W1, 1]], { key: '기간' });
  table('ch_table', 'month_channels', [['목표그룹'], ['주문금액', W1, 1], ['주문수량', N0, 1], ['취소금액', W1, 1], ['반품금액', W1, 1], ['순매출', W1, 1], ['목표', W1, 1], ['달성률(%)', N1, 1], ['수수료율(%)', N1, 1], ['예상정산액', W1, 1], ['정산주기'], ['입금예정']], { key: '목표그룹', total: (r) => r['목표그룹'] === '전체' });
  table('inv_table', 'inv_view', [['상품명'], ['시즌'], ['판매가', W1, 1], ['원가', W1, 1], ['마크업', (v) => num(v, 2), 1], ['입고차수'], ['총입고', N0, 1], ['판매', N0, 1], ['반품', N0, 1], ['취소', N0, 1], ['협찬', N0, 1], ['현재고', N0, 1], ['소진율(%)', N1, 1], ['반품률(%)', N1, 1], ['시트와 차이', (v) => (v > 0 ? '+' : '') + num(v), 1]], {
    key: '상품명', empty: '조건에 맞는 상품이 없어요.',
    tone: (k, r) => (k === '현재고' && r['현재고'] <= window.W.LOW ? 'w-bad' : k === '시트와 차이' && r['시트와 차이'] ? 'w-warn' : ''),
  });
  table('top_table', 'month_products', [['순위', N0], ['상품명'], ['수량', N0, 1], ['금액', W1, 1], ['비중(%)', N1, 1]], { key: '상품명' });
  table('targets_table', 'targets_all', [['년월'], ['목표그룹'], ['목표', W1, 1], ['수수료율', (v) => num(v * 100, 1) + '%', 1], ['정산주기'], ['출처']], { key: '키' });
  table('stock_table', 'stock_new', [['입고일'], ['상품명'], ['시즌'], ['차수'], ['수량', N0, 1], ['판매가', W1, 1], ['원가', W1, 1], ['입력시각', (v) => String(v).slice(0, 16).replace('T', ' ')]], { key: 'id', del: 'data/team/stock_in', filter: (r) => !r['원장반영'], empty: '원장에 아직 옮기지 않은 입고 입력이 없어요.' });
  table('sponsor_table', 'sponsor_new', [['일자'], ['상품명'], ['수량', N0, 1], ['메모'], ['입력시각', (v) => String(v).slice(0, 16).replace('T', ' ')]], { key: 'id', del: 'data/team/sponsor', filter: (r) => !r['원장반영'], empty: '원장에 아직 옮기지 않은 협찬 입력이 없어요.' });
  table('chk_table', 'checks', [['번호'], ['구분'], ['대상'], ['내용'], ['건수', N0, 1]], { key: '번호', filter: (r) => !dash.params().chk || r['구분'] === dash.params().chk, empty: '확인할 항목이 없어요.' });
  table('imp_table', 'imports', [['일시'], ['작업'], ['파일'], ['매출', N0, 1], ['반품', N0, 1], ['취소', N0, 1], ['확인 필요', N0, 1], ['메모']], { key: '일시' });

  dash.draw('gm_head', (tr) => {
    const d = ready('group_month');
    const s = ready('months');
    tr.replaceChildren();
    const months = s.status === 'ok' ? s.data.map((r) => r['년월']).slice(0, 12).reverse() : [];
    const cols = ['목표그룹', ...months, '합계'];
    for (const c of cols) { const th = document.createElement('th'); th.dataset.field = c; if (c !== '목표그룹') th.className = 'r'; th.textContent = c === '목표그룹' ? '판매처' : c === '합계' ? '합계' : `${c.slice(2, 4)}.${c.slice(5)}`; tr.append(th); }
    if (d.status !== 'ok') return;
  });
  dash.draw('gm_body', (tb) => {
    const d = ready('group_month');
    const s = ready('months');
    tb.replaceChildren();
    if (d.status !== 'ok' || s.status !== 'ok') return;
    const months = s.data.map((r) => r['년월']).slice(0, 12).reverse();
    for (const r of d.data) {
      const tr = document.createElement('tr'); tr.dataset.key = r['목표그룹'];
      const a = document.createElement('td'); a.textContent = r['목표그룹']; tr.append(a);
      for (const c of [...months, '합계']) { const td = document.createElement('td'); td.className = 'r'; td.textContent = r[c] ? won(r[c]) : '—'; tr.append(td); }
      tb.append(tr);
    }
  });
})();
