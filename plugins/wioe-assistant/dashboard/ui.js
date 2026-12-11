(function () {
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  function openTab(id) {
    const ids = $$('[data-sec]').map((s) => s.id);
    const btn = $$('[data-tab]').find((b) => b.dataset.tab === id);
    if (!ids.includes(id) || (btn && btn.hidden)) id = 'home';
    const prev = window.wTab;
    window.wTab = id;
    $$('[data-sec]').forEach((s) => { s.hidden = s.id !== id; });
    $$('[data-tab]').forEach((b) => { const on = b.dataset.tab === id; b.classList.toggle('is-on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    dash.setLink(id);
    if (/^t\d+$/.test(id) || /^t\d+$/.test(prev || '')) dash.draw('user_sections'); // 추가 탭은 열 때 그림
  }
  window.wTab = 'home';
  window.wOpenTab = openTab; // 추가 탭(widgets.js가 그림)에서도 씀
  $$('[data-tab]').forEach((b) => b.addEventListener('click', () => openTab(b.dataset.tab)));
  $$('[data-goto]').forEach((b) => b.addEventListener('click', () => openTab(b.dataset.goto)));
  const hash = (location.hash || '').replace('#', '');
  if (hash) openTab(hash);

  let printState = null;
  window.addEventListener('beforeprint', () => { if (printState) return; window.wPrinting = true; dash.draw('user_sections'); printState = $$('[data-sec]').map((s) => [s, s.hidden]); printState.forEach(([s]) => { s.hidden = false; }); });
  window.addEventListener('afterprint', () => { if (!printState) return; window.wPrinting = false; printState.forEach(([s, h]) => { s.hidden = h; }); printState = null; dash.draw('user_sections'); });

  const p0 = dash.params();
  $$('#gran-sel').forEach((el) => { el.value = p0.gran || '월'; el.addEventListener('change', () => dash.setParams({ gran: el.value })); });
  $$('#q').forEach((el) => { el.value = p0.q || ''; let t; el.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => dash.setParams({ q: el.value.trim() || null }), 250); }); });
  $$('#low-only').forEach((el) => { el.checked = !!p0.low; el.addEventListener('change', () => dash.setParams({ low: el.checked || null })); });

  const SETS = {
    home: [['판매처별 실적', 'month_channels'], ['일별 주문금액', 'daily'], ['최근 기록일', 'latest_day']],
    trend: [['기간별 주문금액', 'trend']],
    channels: [['판매처별 실적·정산', 'month_channels'], ['월 목표', 'targets_all'], ['최근 12개월', 'group_month']],
    products: [['상품별 재고(필터)', 'inv_view'], ['상품별 재고(전체)', 'inventory'], ['월 상품 순위', 'month_products']],
    checks: [['확인 필요 항목', 'checks'], ['업로드 기록', 'imports']],
    all: [['매출', 'sales'], ['반품', 'returns'], ['취소', 'cancels'], ['상품별 재고', 'inventory'], ['월 목표', 'targets_all'], ['입고', 'stock_hist'], ['협찬', 'sponsor_hist'], ['판매처별 실적', 'month_channels'], ['확인 필요 항목', 'checks']],
  };
  const NAMES = { home: '홈', trend: '매출추이', channels: '채널정산', products: '상품재고', checks: '데이터점검', all: '전체데이터' };
  async function waitData(ids) {
    for (let i = 0; i < 60; i++) {
      const st = ids.map((id) => dash.data(id).status);
      if (st.every((s) => s !== 'loading')) return st.every((s) => s === 'ok');
      await new Promise((r) => setTimeout(r, 300));
    }
    return false;
  }
  $$('[data-export]').forEach((b) => b.addEventListener('click', async () => {
    const key = b.dataset.export, set = SETS[key];
    $$('#export-fail').forEach((p) => { p.hidden = true; });
    const ok = await waitData(set.map((s) => s[1]));
    $$('#export-wait').forEach((p) => { p.hidden = ok; });
    if (!ok) return;
    try {
      const sheets = set.map(([name, id]) => {
        const d = dash.data(id);
        const rows = Array.isArray(d.data) ? d.data : [];
        const cols = (d.columns && d.columns.length ? d.columns : [...new Set(rows.flatMap((r) => Object.keys(r)))]);
        return { name, columns: cols, rows };
      });
      const blob = window.wioeXlsx.build(sheets);
      const dl = await claude.use('downloads');
      if (!dl) throw new Error('no downloads');
      const m = dash.params().month || '';
      await dl.save({ filename: `위오이_${NAMES[key]}${m && key !== 'all' ? '_' + m : ''}_${new Date().toISOString().slice(0, 10)}.xlsx`, data: blob });
    } catch (e) {
      if (!e || e.code !== 'declined') $$('#export-fail').forEach((p) => { p.hidden = false; });
    }
  }));
})();
