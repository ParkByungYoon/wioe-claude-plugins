/* 대시보드 구성: 구성표(layout)의 추가 위젯을 레시피 엔진(recipe.js)으로 계산해 그린다.
 * 숫자는 모두 calc 'widget_rows'에서 나온다(출처 표시용). 반올림·형식 규칙은 scripts/dashboard_layout.py와 같다.
 */
(function () {
  const won = window.W.won;
  const FMT_DEC = { 원: 0, 개: 0, '%': 1, 소수: 2 };
  let GFMT = {}; // 용어집의 열 형식 (calc가 glossary에서 채움)
  function colFormat(col, show) {
    const f = (show && show['형식'] && show['형식'][col]) || GFMT[col];
    if (f) return f;
    const c = String(col);
    if (c.includes('수수료율')) return '소수';
    if (['률', '율', '구성비', '대비', '비중', '%'].some((k) => c.includes(k))) return '%';
    if (['금액', '매출', '정산', '목표', '원가', '판매가', '객단가', '마진', '하루평균'].some((k) => c.includes(k))) return '원';
    if (['수량', '개수', '재고', '건수', '상품수', '주문수', '부족'].some((k) => c.includes(k)) || c.endsWith('수')) return '개';
    return '소수';
  }
  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  function rnd(v, fmt) {
    if (!isNum(v)) return typeof v === 'number' ? null : v;
    const f = 10 ** (FMT_DEC[fmt] ?? 2);
    return Math.floor(v * f + 0.5) / f;
  }
  function fmtVal(v, fmt) {
    if (v === null || v === undefined || v === '') return '—';
    if (!isNum(v)) return String(v);
    const d = FMT_DEC[fmt] ?? 2;
    return v.toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  const UNIT = { 원: '원', 개: '개', '%': '%', 소수: '' };
  const short = (v) => (Math.abs(v) >= 1e8 ? `${(v / 1e8).toLocaleString('ko-KR', { maximumFractionDigits: 1 })}억` : Math.abs(v) >= 1e4 ? `${(v / 1e4).toLocaleString('ko-KR', { maximumFractionDigits: 1 })}만` : v.toLocaleString('ko-KR', { maximumFractionDigits: 2 }));
  const TIME = ['일자', '주', '년월'];
  const parse = (s, d) => { try { return s ? JSON.parse(s) : d; } catch (e) { return d; } };

  function expand(r, g) {
    if (r && r['용어'] && g[r['용어']]) return expand(window.RecipeEngine.mergeTerm(JSON.parse(JSON.stringify(g[r['용어']])), r), g);
    return r;
  }

  // ---------- 계산 ----------
  dash.calc('widget_results', {
    title: '추가 위젯 계산',
    description: '구성표의 추가 위젯마다 레시피를 원장 사본(매출·반품·취소·입고·협찬·월목표·상품)으로 계산한 결과. 기준일은 매출 마지막 기록일(기준 월을 고르면 그 달의 마지막 기록일). 같은 레시피를 Claude가 파이썬으로 검산함.',
    inputs: ['layout', 'glossary', 'sales', 'returns', 'cancels', 'stock_hist', 'sponsor_hist', 'targets_hist', 'products'],
    fn: (layout, glossary, sales, returns, cancels, stockHist, sponsorHist, targetsHist, products) => {
      const widgets = (layout || []).filter((r) => r['종류'] === '위젯');
      const out = {};
      const g = {}, gf = {};
      for (const r of glossary || []) { g[r['용어']] = parse(r['레시피'], {}); Object.assign(gf, parse(r['형식'], {})); }
      GFMT = gf;
      if (!widgets.length) return out;
      const data = window.RecipeEngine.prepare({ 매출: sales, 반품: returns, 취소: cancels, 입고: stockHist, 협찬: sponsorHist, 월목표: targetsHist, 상품: products }, { month: dash.params().month || '' });
      for (const w of widgets) {
        const recipe = parse(w['레시피'], null), show = parse(w['표시'], {});
        try {
          if (!recipe) throw new Error('레시피를 읽을 수 없어요');
          const res = window.RecipeEngine.run(recipe, data, g);
          const ex = expand(recipe, g);
          const keys = (ex['다시묶기'] && ex['다시묶기']['묶기']) || ex['묶기'] || [];
          const cols = (res.columns || Object.keys(res[0] || {})).filter((c) => !String(c).startsWith('_'));
          const rows = res.map((row) => { const o = {}; for (const c of cols) o[c] = rnd(row[c], colFormat(c, show)); return o; });
          out[w.id] = { cols, rows, keys, error: '' };
        } catch (e) {
          out[w.id] = { cols: [], rows: [], keys: [], error: String((e && e.message) || e) };
        }
      }
      return out;
    },
  });
  dash.calc('widget_rows', {
    title: '추가 위젯 값',
    description: '추가 위젯 계산 결과를 화면에 나오는 형식대로 반올림한 값. 위젯 열이 어느 위젯인지, 행키가 그 위젯의 몇 번째 줄인지.',
    inputs: ['widget_results'],
    fn: (results) => {
      const rows = [];
      for (const [id, r] of Object.entries(results || {})) r.rows.forEach((row, i) => rows.push({ 위젯: id, 행키: `${id}:${i}`, ...row }));
      return rows;
    },
  });

  // ---------- 그리기 도우미 ----------
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const note = (t, cls = 'w-note') => el('p', cls, t);
  function tooltip(box) { const t = el('div', 'w-tip'); t.hidden = true; box.append(t); return t; }
  function showTip(tip, box, ev, text) {
    tip.hidden = false; tip.textContent = text;
    const b = box.getBoundingClientRect(), W0 = box.clientWidth;
    let x = ev.clientX - b.left + 12; if (x > W0 - 180) x = Math.max(0, x - 190);
    tip.style.left = x + 'px'; tip.style.top = Math.max(0, ev.clientY - b.top - 34) + 'px';
  }
  const color = (i) => dash.colors[i % dash.colors.length];
  // 범례에서 끈 계열: 보는 사람마다 따로, 이 브라우저에 기억 (저장이 안 되는 곳에서는 이번에만)
  const HKEY = 'wioe-legend-hidden';
  const HIDE = (() => { try { return JSON.parse(localStorage.getItem(HKEY) || '{}') || {}; } catch (e) { return {}; } })();
  const isOff = (w, n) => !!(w && HIDE[w.id] && HIDE[w.id].includes(keyText(n)));
  function toggle(w, n) {
    const k = keyText(n), cur = new Set(HIDE[w.id] || []);
    if (cur.has(k)) cur.delete(k); else cur.add(k);
    if (cur.size) HIDE[w.id] = [...cur]; else delete HIDE[w.id];
    try { localStorage.setItem(HKEY, JSON.stringify(HIDE)); } catch (e) { /* 저장 못 해도 이번 화면에는 적용 */ }
  }
  function legend(box, names, w, redraw) {
    if (names.length < 2) return;
    const lg = el('div', 'w-legend');
    const anyOff = names.some((n) => isOff(w, n));
    names.forEach((n, i) => {
      const off = isOff(w, n);
      const b = el('button', 'w-lg' + (off ? ' is-off' : '')); b.type = 'button';
      b.setAttribute('aria-pressed', off ? 'false' : 'true');
      b.title = off ? '눌러서 다시 보기' : '눌러서 숨기기';
      const dot = el('i'); dot.style.background = color(i);
      b.append(dot, document.createTextNode(keyText(n)));
      if (w && redraw) b.addEventListener('click', () => { toggle(w, n); redraw(); });
      lg.append(b);
    });
    if (anyOff && w && redraw) {
      const all = el('button', 'w-lg w-lg-all', '모두 보기'); all.type = 'button';
      all.addEventListener('click', () => { delete HIDE[w.id]; try { localStorage.setItem(HKEY, JSON.stringify(HIDE)); } catch (e) { /* 이번에만 */ } redraw(); });
      lg.append(all);
    }
    box.append(lg);
  }
  const allOffNote = (box) => box.append(note('모든 항목을 숨겼어요. 아래 이름을 눌러 다시 보세요.'));
  const keyText = (v) => (v === null || v === undefined || v === '' ? '(빈 값)' : String(v));
  const xLabel = (v) => { const s = keyText(v); return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s.slice(5) : /^\d{4}-\d{2}$/.test(s) ? `${s.slice(2, 4)}.${s.slice(5)}` : s.length > 14 ? s.slice(0, 13) + '…' : s; };
  function measure(svg, texts) {
    let m = 0;
    for (const t of texts) { const p = svg.append('text').text(t); m = Math.max(m, p.node().getComputedTextLength()); p.remove(); }
    return Math.ceil(m);
  }
  function frame(box, label, h = 240) {
    const W0 = Math.max(260, box.clientWidth || 600);
    const svg = d3.select(box).append('svg').attr('width', W0).attr('height', h).attr('role', 'img').attr('aria-label', label);
    return { svg, W0, H: h };
  }
  function yAxis(svg, y, ml, W0, right) {
    const g = svg.append('g').attr('transform', `translate(${right ? W0 - right : ml},0)`)
      .call((right ? d3.axisRight(y) : d3.axisLeft(y)).ticks(4).tickFormat(short).tickSize(right ? 0 : -(W0 - ml - (right || 8))));
    g.select('.domain').remove(); g.selectAll('line').style('stroke', 'var(--cds-chart-grid)');
    if (right) g.selectAll('text').attr('dx', 4);
  }
  function xAxisBand(svg, x, H, domain) {
    const widest = measure(svg, domain.slice(0, 200).map(xLabel)) + 14;
    const span = Math.abs(x.range()[1] - x.range()[0]);
    const every = Math.max(1, Math.ceil(domain.length / Math.max(1, Math.floor(span / widest))));
    svg.append('g').attr('transform', `translate(0,${H - 26})`).call(d3.axisBottom(x).tickValues(domain.filter((_, i) => i % every === 0)).tickFormat(xLabel).tickSize(0).tickPadding(8))
      .call((g) => g.select('.domain').style('stroke', 'var(--cds-chart-axis)'));
  }
  function pickValue(res, show) {
    if (show['값']) return show['값'];
    return res.cols.find((c) => !res.keys.includes(c) && res.rows.some((r) => isNum(r[c])));
  }
  function seriesSplit(res) {
    const tk = res.keys.find((k) => TIME.includes(k));
    const x = tk || res.keys[0];
    const s = res.keys.find((k) => k !== x);
    return { x, s };
  }
  const uniq = (a) => [...new Set(a)];

  // ---------- 차트 ----------
  const CH = {};
  CH['숫자'] = (box, res, show, w) => {
    const v = pickValue(res, show), r = res.rows[0] || {}, f = colFormat(v, show);
    const p = el('p', 'w-v');
    const s = el('span', '', fmtVal(r[v], f));
    Object.assign(s.dataset, { source: 'widget_rows', where: `행키=${w.id}:0`, field: v });
    p.append(s); if (UNIT[f] && isNum(r[v])) p.append(document.createTextNode(UNIT[f]));
    box.append(p);
    for (const b of show['보조'] || []) {
      if (!b || !b['열']) continue;
      const bf = colFormat(b['열'], show);
      const n = el('p', 'w-n'); n.append(document.createTextNode(`${b['이름'] || b['열']} `));
      const sp = el('span', '', fmtVal(r[b['열']], bf)); Object.assign(sp.dataset, { source: 'widget_rows', where: `행키=${w.id}:0`, field: b['열'] });
      n.append(sp); if (UNIT[bf] && isNum(r[b['열']])) n.append(document.createTextNode(UNIT[bf]));
      box.append(n);
    }
    if (res.rows.length > 1) box.append(note(`첫 줄만 보여요 (결과 ${res.rows.length}줄)`));
  };
  CH['표'] = (box, res, show, w) => {
    const cols = (show['열'] && show['열'].length ? show['열'] : res.cols);
    const wrap = el('div', 'w-tw'), t = el('table', 'w-t');
    Object.assign(t.dataset, { source: 'widget_rows', rowKey: '행키' });
    const hr = el('tr');
    for (const c of cols) {
      const f = colFormat(c, show);
      const th = el('th', f === '글자' ? '' : '', String(c) + (f === '%' && !String(c).includes('%') ? '(%)' : ''));
      th.dataset.field = c;
      if (res.rows.some((r) => isNum(r[c]))) th.className = 'r';
      hr.append(th);
    }
    const thead = el('thead'); thead.append(hr);
    const tb = el('tbody');
    res.rows.slice(0, 1000).forEach((r, i) => {
      const tr = el('tr'); tr.dataset.key = `${w.id}:${i}`;
      for (const c of cols) { const td = el('td', isNum(r[c]) ? 'r' : '', fmtVal(r[c], colFormat(c, show))); tr.append(td); }
      tb.append(tr);
    });
    t.append(thead, tb); wrap.append(t); box.append(wrap);
    if (res.rows.length > 1000) box.append(note(`처음 1,000줄만 보여요 (모두 ${res.rows.length.toLocaleString('ko-KR')}줄)`));
  };
  CH['꺾은선'] = (box, res, show, w, redraw) => {
    const { x, s } = seriesSplit(res), v = pickValue(res, show);
    const xs = uniq(res.rows.map((r) => r[x])).sort();
    const names = s ? uniq(res.rows.map((r) => r[s])) : [v];
    const on = s ? names.filter((n) => !isOff(w, n)) : names;
    if (!on.length) { allOffNote(box); legend(box, names, w, redraw); return; }
    const { svg, W0, H } = frame(box, `${v}의 ${x}별 추이`);
    const vals = res.rows.filter((r) => !s || on.includes(r[s])).map((r) => r[v]).filter(isNum);
    const y = d3.scaleLinear().domain([Math.min(0, d3.min(vals) || 0), d3.max(vals) || 1]).nice().range([H - 26, 10]);
    const ml = measure(svg, y.ticks(4).map(short)) + 10;
    const xp = d3.scalePoint().domain(xs).range([ml + 6, W0 - Math.max(10, measure(svg, [xLabel(xs[xs.length - 1])]) / 2 + 4)]);
    yAxis(svg, y, ml, W0);
    xAxisBand(svg, xp, H, xs);
    const tip = tooltip(box);
    names.forEach((n, i) => {
      if (!on.includes(n)) return;
      const pts = res.rows.filter((r) => (s ? r[s] === n : true) && isNum(r[v])).sort((a, b) => (a[x] < b[x] ? -1 : 1));
      svg.append('path').datum(pts).attr('fill', 'none').attr('stroke-width', 2).style('stroke', color(i)).attr('d', d3.line().x((r) => xp(r[x])).y((r) => y(r[v])));
      svg.append('g').selectAll('circle').data(pts).join('circle').attr('cx', (r) => xp(r[x])).attr('cy', (r) => y(r[v])).attr('r', 3).style('fill', color(i))
        .on('mousemove', (ev, r) => showTip(tip, box, ev, `${s ? r[s] + ' · ' : ''}${r[x]} · ${fmtVal(r[v], colFormat(v, show))}${UNIT[colFormat(v, show)]}`)).on('mouseleave', () => { tip.hidden = true; });
    });
    legend(box, s ? names : [], w, redraw);
  };
  function barsCommon(box, res, show, mode) {
    const { x, s } = seriesSplit(res);
    let values = show['값들'] && show['값들'].length ? show['값들'] : null;
    const v = pickValue(res, show);
    const xs = uniq(res.rows.map((r) => r[x]));
    if (TIME.includes(x)) xs.sort();
    let names, get;
    if (values) { names = values; get = (xv, n) => { const r = res.rows.find((q) => q[x] === xv); return r ? r[n] : null; }; }
    else if (s && mode !== 'single') { names = uniq(res.rows.map((r) => r[s])); get = (xv, n) => { const r = res.rows.find((q) => q[x] === xv && q[s] === n); return r ? r[v] : null; }; values = null; }
    else { names = [v]; get = (xv) => { const r = res.rows.find((q) => q[x] === xv); return r ? r[v] : null; }; }
    return { x, xs, names, get, v };
  }
  CH['막대'] = (box, res, show) => {
    const { x, xs, names, get } = barsCommon(box, res, show, 'single');
    const n = names[0], f = colFormat(n, show);
    const { svg, W0, H } = frame(box, `${x}별 ${n} 막대 차트`);
    const vals = xs.map((k) => get(k, n)).filter(isNum);
    const y = d3.scaleLinear().domain([Math.min(0, d3.min(vals) || 0), d3.max(vals) || 1]).nice().range([H - 26, 10]);
    const ml = measure(svg, y.ticks(4).map(short)) + 10;
    const xb = d3.scaleBand().domain(xs).range([ml, W0 - 6]).padding(0.2);
    yAxis(svg, y, ml, W0); xAxisBand(svg, xb, H, xs);
    const tip = tooltip(box);
    svg.append('g').selectAll('rect').data(xs.filter((k) => isNum(get(k, n)))).join('rect').attr('x', (k) => xb(k)).attr('width', xb.bandwidth())
      .attr('y', (k) => y(Math.max(0, get(k, n)))).attr('height', (k) => Math.abs(y(get(k, n)) - y(0))).attr('rx', 2).style('fill', color(0))
      .on('mousemove', (ev, k) => showTip(tip, box, ev, `${k} · ${fmtVal(get(k, n), f)}${UNIT[f]}`)).on('mouseleave', () => { tip.hidden = true; });
  };
  CH['가로 막대'] = (box, res, show) => {
    const { x, xs, names, get } = barsCommon(box, res, show, 'single');
    const n = names[0], f = colFormat(n, show);
    const H = Math.max(120, xs.length * 26 + 30);
    const { svg, W0 } = frame(box, `${x}별 ${n} 가로 막대 차트`, H);
    const labels = xs.map((k) => { const t = keyText(k); return t.length > 28 ? t.slice(0, 27) + '…' : t; });
    const ml = Math.min(Math.floor(W0 * 0.42), measure(svg, labels) + 12);
    const vals = xs.map((k) => get(k, n)).filter(isNum);
    const valW = measure(svg, vals.map((q) => fmtVal(q, f))) + 8;
    const xl = d3.scaleLinear().domain([Math.min(0, d3.min(vals) || 0), d3.max(vals) || 1]).nice().range([ml, W0 - valW]);
    const yb = d3.scaleBand().domain(xs).range([6, H - 6]).padding(0.25);
    const g = svg.append('g');
    xs.forEach((k, i) => {
      g.append('text').attr('x', ml - 8).attr('y', yb(k) + yb.bandwidth() / 2).attr('dy', '0.35em').attr('text-anchor', 'end').text(labels[i]);
      const val = get(k, n);
      if (!isNum(val)) return;
      g.append('rect').attr('x', xl(Math.min(0, val))).attr('y', yb(k)).attr('height', yb.bandwidth()).attr('width', Math.abs(xl(val) - xl(0))).attr('rx', 2).style('fill', color(0));
      g.append('text').attr('x', xl(Math.max(0, val)) + 4).attr('y', yb(k) + yb.bandwidth() / 2).attr('dy', '0.35em').text(fmtVal(val, f));
    });
  };
  function multiBars(box, res, show, stacked, w, redraw) {
    const { x, xs, names, get } = barsCommon(box, res, show, 'multi');
    const f = colFormat(names.length && show['값들'] ? names[0] : pickValue(res, show), show);
    const on = names.filter((n) => !isOff(w, n));
    if (!on.length) { allOffNote(box); legend(box, names, w, redraw); return; }
    const { svg, W0, H } = frame(box, `${x}별 ${stacked ? '누적' : '묶은'} 막대 차트`);
    let max = 0, min = 0;
    for (const k of xs) {
      const vs = on.map((n) => get(k, n)).filter(isNum);
      if (stacked) { max = Math.max(max, vs.filter((q) => q > 0).reduce((a, b) => a + b, 0)); min = Math.min(min, vs.filter((q) => q < 0).reduce((a, b) => a + b, 0)); }
      else { max = Math.max(max, ...vs, 0); min = Math.min(min, ...vs, 0); }
    }
    const y = d3.scaleLinear().domain([min, max || 1]).nice().range([H - 26, 10]);
    const ml = measure(svg, y.ticks(4).map(short)) + 10;
    const xb = d3.scaleBand().domain(xs).range([ml, W0 - 6]).padding(0.2);
    const inner = d3.scaleBand().domain(on.map(String)).range([0, xb.bandwidth()]).padding(0.08);
    yAxis(svg, y, ml, W0); xAxisBand(svg, xb, H, xs);
    const tip = tooltip(box);
    for (const k of xs) {
      let up = 0, down = 0;
      names.forEach((n, i) => {
        const val = get(k, n);
        if (!isNum(val) || !on.includes(n)) return;
        let y0, y1, xx, ww;
        if (stacked) { if (val >= 0) { y0 = up; up += val; y1 = up; } else { y0 = down; down += val; y1 = down; } xx = xb(k); ww = xb.bandwidth(); }
        else { y0 = 0; y1 = val; xx = xb(k) + inner(String(n)); ww = inner.bandwidth(); }
        svg.append('rect').attr('x', xx).attr('width', ww).attr('y', y(Math.max(y0, y1))).attr('height', Math.abs(y(y0) - y(y1))).style('fill', color(i))
          .on('mousemove', (ev) => showTip(tip, box, ev, `${k} · ${n} · ${fmtVal(val, show['값들'] ? colFormat(n, show) : f)}${UNIT[show['값들'] ? colFormat(n, show) : f]}`)).on('mouseleave', () => { tip.hidden = true; });
      });
    }
    legend(box, names, w, redraw);
  }
  CH['누적 막대'] = (box, res, show, w, redraw) => multiBars(box, res, show, true, w, redraw);
  CH['묶은 막대'] = (box, res, show, w, redraw) => multiBars(box, res, show, false, w, redraw);
  CH['막대 + 선'] = (box, res, show, w, redraw) => {
    const { x, xs, get } = barsCommon(box, res, show, 'single');
    const bv = pickValue(res, show), lv = show['선'], bf = colFormat(bv, show), lf = colFormat(lv, show);
    const bOn = !isOff(w, bv), lOn = !isOff(w, lv);
    if (!bOn && !lOn) { allOffNote(box); legend(box, [bv, lv], w, redraw); return; }
    const lget = (k) => { const r = res.rows.find((q) => q[x] === k); return r ? r[lv] : null; };
    const { svg, W0, H } = frame(box, `${x}별 ${bv} 막대와 ${lv} 선`);
    const bvals = xs.map((k) => get(k, bv)).filter(isNum), lvals = xs.map(lget).filter(isNum);
    const y = d3.scaleLinear().domain([Math.min(0, d3.min(bvals) || 0), d3.max(bvals) || 1]).nice().range([H - 26, 10]);
    const y2 = d3.scaleLinear().domain([Math.min(0, d3.min(lvals) || 0), d3.max(lvals) || 1]).nice().range([H - 26, 10]);
    const ml = measure(svg, y.ticks(4).map(short)) + 10, mr = measure(svg, y2.ticks(4).map(short)) + 12;
    const xb = d3.scaleBand().domain(xs).range([ml, W0 - mr]).padding(0.2);
    yAxis(svg, y, ml, W0 - mr + 8); yAxis(svg, y2, ml, W0, mr);
    xAxisBand(svg, xb, H, xs);
    const tip = tooltip(box);
    const ok = bOn ? xs.filter((k) => isNum(get(k, bv))) : [];
    svg.append('g').selectAll('rect').data(ok).join('rect').attr('x', (k) => xb(k)).attr('width', xb.bandwidth()).attr('y', (k) => y(Math.max(0, get(k, bv)))).attr('height', (k) => Math.abs(y(get(k, bv)) - y(0))).style('fill', color(0))
      .on('mousemove', (ev, k) => showTip(tip, box, ev, `${k} · ${bv} ${fmtVal(get(k, bv), bf)}${UNIT[bf]} · ${lv} ${fmtVal(lget(k), lf)}${UNIT[lf]}`)).on('mouseleave', () => { tip.hidden = true; });
    const pts = lOn ? xs.filter((k) => isNum(lget(k))) : [];
    if (pts.length) svg.append('path').datum(pts).attr('fill', 'none').attr('stroke-width', 2).style('stroke', color(1)).attr('d', d3.line().x((k) => xb(k) + xb.bandwidth() / 2).y((k) => y2(lget(k))));
    legend(box, [bv, lv], w, redraw);
  };
  CH['진행 막대'] = (box, res, show, w) => {
    const { x } = seriesSplit(res), v = pickValue(res, show), f = colFormat(v, show);
    res.rows.forEach((r, i) => {
      const row = el('div', 'w-ach');
      const a = el('span', '', keyText(r[x]));
      const tr = el('div', 'w-track'), fl = el('div', 'w-fill');
      const val = r[v];
      fl.style.width = (isNum(val) ? Math.max(0, Math.min(100, val)) : 0) + '%';
      fl.style.background = isNum(val) && val >= 100 ? 'var(--color-ok)' : color(0);
      tr.append(fl);
      const t = el('span', 'w-muted'); t.style.textAlign = 'right';
      const sp = el('span', '', fmtVal(val, f)); Object.assign(sp.dataset, { source: 'widget_rows', where: `행키=${w.id}:${i}`, field: v });
      t.append(sp); if (isNum(val)) t.append(document.createTextNode(UNIT[f]));
      row.append(a, tr, t); box.append(row);
    });
  };
  CH['표 펼침'] = (box, res, show) => {
    const [a, b] = res.keys, v = pickValue(res, show), f = colFormat(v, show);
    const rowsK = uniq(res.rows.map((r) => r[a])), colsK = uniq(res.rows.map((r) => r[b]));
    if (TIME.includes(b)) colsK.sort();
    const wrap = el('div', 'w-tw'), t = el('table', 'w-t'), hr = el('tr');
    hr.append(el('th', '', String(a)));
    for (const c of colsK) hr.append(el('th', 'r', xLabel(c)));
    const thead = el('thead'); thead.append(hr);
    const tb = el('tbody'), m = new Map(res.rows.map((r) => [JSON.stringify([r[a], r[b]]), r[v]]));
    for (const rk of rowsK) {
      const tr = el('tr'); tr.append(el('td', '', keyText(rk)));
      for (const c of colsK) tr.append(el('td', 'r', fmtVal(m.has(JSON.stringify([rk, c])) ? m.get(JSON.stringify([rk, c])) : null, f)));
      tb.append(tr);
    }
    t.append(thead, tb); wrap.append(t); box.append(wrap);
    box.append(note(`칸: ${v}${UNIT[f] ? ` (${UNIT[f]})` : ''}`));
  };
  CH['달력'] = (box, res, show, w) => {
    const v = pickValue(res, show), f = colFormat(v, show);
    const byDay = new Map(res.rows.map((r, i) => [r['일자'], [r[v], i]]));
    const months = uniq(res.rows.map((r) => String(r['일자']).slice(0, 7))).filter((m) => /^\d{4}-\d{2}$/.test(m)).sort();
    const max = d3.max(res.rows, (r) => (isNum(r[v]) ? r[v] : 0)) || 1;
    for (const m of months.slice(-3)) {
      const [yy, mm] = m.split('-').map(Number);
      if (months.length > 1) box.append(el('p', 'w-k', `${yy}년 ${mm}월`));
      const grid = el('div', 'w-cal');
      for (const d of '월화수목금토일') grid.append(el('div', 'w-cal-h', d));
      const first = (new Date(Date.UTC(yy, mm - 1, 1)).getUTCDay() + 6) % 7, days = new Date(Date.UTC(yy, mm, 0)).getUTCDate();
      for (let i = 0; i < first; i++) grid.append(el('div', 'w-cal-e'));
      for (let d = 1; d <= days; d++) {
        const key = `${m}-${String(d).padStart(2, '0')}`, hit = byDay.get(key);
        const c = el('div', 'w-cal-d');
        c.append(el('span', 'w-cal-n', String(d)));
        if (hit && isNum(hit[0])) {
          const s = el('span', 'w-cal-v', short(hit[0])); Object.assign(s.dataset, { source: 'widget_rows', where: `행키=${w.id}:${hit[1]}`, field: v });
          c.append(s);
          c.style.setProperty('--w-cal-a', String(0.12 + 0.6 * Math.max(0, hit[0]) / max));
          c.style.setProperty('--w-cal-c', color(0));
          c.classList.add('is-on');
          c.title = `${key} · ${fmtVal(hit[0], f)}${UNIT[f]}`;
        }
        grid.append(c);
      }
      box.append(grid);
    }
  };

  // ---------- 위젯 카드 ----------
  function card(w, results, parent) {
    const c = el('div', 'w-card'); c.id = `cw-${w.id}`; c.dataset.embeddable = '';
    parent.append(c); // 폭을 알고 그리도록 먼저 붙임
    c.append(el('h2', 'w-h', w['이름'] || w.id));
    if (w['설명']) c.append(note(w['설명']));
    const box = el('div', w['차트'] === '숫자' || w['차트'] === '표' || w['차트'] === '표 펼침' || w['차트'] === '진행 막대' || w['차트'] === '달력' ? '' : 'w-chart');
    box.dataset.source = 'widget_rows';
    c.append(box);
    const res = results ? results[w.id] : null;
    if (!res) { box.classList.add('dash-skeleton'); box.textContent = '—'; return c; }
    if (res.error) { box.append(note(`이 위젯을 계산하지 못했어요: ${res.error}`, 'w-note w-bad')); return c; }
    if (!res.rows.length) { box.append(note('이 조건에 해당하는 기록이 없어요.')); return c; }
    const show = parse(w['표시'], {});
    const fn = CH[w['차트']] || CH['표'];
    const draw = () => {
      box.replaceChildren();
      try { fn(box, res, show, w, draw); } catch (e) { box.replaceChildren(note(`이 위젯을 그리지 못했어요: ${e.message}`, 'w-note w-bad')); }
    };
    draw();
    return c;
  }
  function layoutRows() { const d = dash.data('layout'); return d.status === 'ok' && Array.isArray(d.data) ? d.data : []; }
  function resultsNow() {
    const d = dash.data('widget_results');
    return { status: d.status, data: d.status === 'ok' ? d.data : null };
  }
  function fill(box, list) {
    const r = resultsNow();
    box.replaceChildren();
    if (r.status === 'error') { box.append(note('추가 위젯을 계산하지 못했어요.', 'w-note w-bad')); return; }
    for (const w of list) card(w, r.data, box);
  }
  const widgetsOf = (tab, pos) => layoutRows().filter((r) => r['종류'] === '위젯' && r['탭'] === tab && r['위치'] === pos).sort((a, b) => a['순서'] - b['순서']);

  for (const tab of ['home', 'trend', 'channels', 'products', 'checks']) {
    for (const [pos, key] of [['위', 'top'], ['아래', 'bottom']]) {
      dash.draw(`cw_${tab}_${key}`, (box) => {
        const list = widgetsOf(tab, pos);
        if (!list.length) { box.replaceChildren(); return; }
        fill(box, list);
      });
    }
  }

  // 추가 탭: 버튼과 내용
  const userTabs = () => layoutRows().filter((r) => r['종류'] === '탭').sort((a, b) => a['순서'] - b['순서']);
  const hiddenIds = () => new Set(layoutRows().filter((r) => r['종류'] === '숨김').map((r) => r.id));
  dash.draw('user_tabs', (span) => {
    const hid = hiddenIds();
    span.replaceChildren(...userTabs().filter((t) => !hid.has(t.id)).map((t) => {
      const b = el('button', 'w-tab', t['이름']);
      b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.tab = t.id;
      const on = window.wTab === t.id;
      b.classList.toggle('is-on', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.addEventListener('click', () => window.wOpenTab && window.wOpenTab(t.id));
      return b;
    }));
  });
  dash.draw('user_sections', (holder) => {
    const hid = hiddenIds();
    const tabs = userTabs().filter((t) => !hid.has(t.id));
    holder.replaceChildren();
    for (const t of tabs) {
      const sec = el('section', 'w-sec'); sec.id = t.id; sec.dataset.sec = '';
      const open = window.wTab === t.id;
      sec.hidden = !open && !window.wPrinting;
      const list = widgetsOf(t.id, '위').concat(widgetsOf(t.id, '아래'));
      if (!list.length) sec.append(note('아직 이 탭에 위젯이 없어요. Claude에게 "이 탭에 ○○ 차트 추가해줘"라고 말해보세요.'));
      holder.append(sec);
      if (list.length && (open || window.wPrinting)) fill(sec, list); // 닫힌 탭은 열 때 그림 (폭을 알아야 해서)
    }
    if (!window.wHashDone && dash.data('layout').status === 'ok') {
      window.wHashDone = true;
      const h = (location.hash || '').replace('#', '');
      if (h && tabs.some((t) => t.id === h) && window.wOpenTab) setTimeout(() => window.wOpenTab(h), 0);
    }
  });

  // 예외 요청 목록 (데이터 점검 탭)
  dash.draw('exc_table', (tb) => {
    tb.replaceChildren();
    const rows = layoutRows().filter((r) => r['종류'] === '예외요청');
    if (!rows.length) { const tr = el('tr'), td = el('td', 'w-muted', '기록된 예외 요청이 없어요.'); td.colSpan = 4; tr.append(td); tb.append(tr); return; }
    for (const r of rows) {
      const tr = el('tr'); tr.dataset.key = r.id;
      for (const k of ['id', '이름', '설명', '상태']) tr.append(el('td', '', String(r[k] ?? '')));
      tb.append(tr);
    }
  });

  // 기본 카드·탭 숨기기 (구성표의 숨김)
  dash.onData(() => {
    const d = dash.data('layout');
    if (d.status !== 'ok') return;
    const hid = hiddenIds();
    const builtin = ['home-alert', 'home-kpis', 'kpi-amt', 'kpi-rate', 'kpi-pace', 'kpi-net', 'kpi-day', 'home-daily', 'home-ach', 'trend-chart-card', 'trend-table-card',
      'ch-table-card', 'targets-card', 'gm-card', 'inv-kpis', 'inv-card', 'top-card', 'basis-card', 'chk-card', 'exc-card', 'imp-card'];
    for (const id of builtin) document.querySelectorAll(`#${id}`).forEach((e) => { e.hidden = hid.has(id); });
    let reopen = false;
    for (const t of ['trend', 'channels', 'products', 'checks']) {
      document.querySelectorAll(`[data-tab="${t}"]`).forEach((b) => { b.hidden = hid.has(t); });
      if (hid.has(t) && window.wTab === t) reopen = true;
    }
    if (reopen && window.wOpenTab) window.wOpenTab('home');
  });
})();
