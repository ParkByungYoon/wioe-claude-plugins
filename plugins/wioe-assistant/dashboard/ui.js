(function () {
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  function openTab(id) {
    const ids = $$('[data-sec]').map((s) => s.id);
    if (!ids.includes(id)) id = 'home';
    $$('[data-sec]').forEach((s) => { s.hidden = s.id !== id; });
    $$('[data-tab]').forEach((b) => { const on = b.dataset.tab === id; b.classList.toggle('is-on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    dash.setLink(id);
  }
  $$('[data-tab]').forEach((b) => b.addEventListener('click', () => openTab(b.dataset.tab)));
  $$('[data-goto]').forEach((b) => b.addEventListener('click', () => openTab(b.dataset.goto)));
  const hash = (location.hash || '').replace('#', '');
  if (hash) openTab(hash);

  let printState = null;
  window.addEventListener('beforeprint', () => { if (printState) return; printState = $$('[data-sec]').map((s) => [s, s.hidden]); printState.forEach(([s]) => { s.hidden = false; }); });
  window.addEventListener('afterprint', () => { if (!printState) return; printState.forEach(([s, h]) => { s.hidden = h; }); printState = null; });

  const p0 = dash.params();
  $$('#gran-sel').forEach((el) => { el.value = p0.gran || '월'; el.addEventListener('change', () => dash.setParams({ gran: el.value })); });
  $$('#q').forEach((el) => { el.value = p0.q || ''; let t; el.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => dash.setParams({ q: el.value.trim() || null }), 250); }); });
  $$('#low-only').forEach((el) => { el.checked = !!p0.low; el.addEventListener('change', () => dash.setParams({ low: el.checked || null })); });

  function showMsg(form, kind) {
    $$(`[data-msg^="${form}-"]`).forEach((p) => { p.hidden = p.dataset.msg !== `${form}-${kind}`; });
  }
  async function save(path, row) {
    const [db, user] = await Promise.all([claude.use('db'), claude.use('user')]);
    if (!db) throw new Error('no db');
    let uid = '';
    try { uid = user ? await user.id() : ''; } catch { uid = ''; }
    await db.collection(path).add({ ...row, 입력시각: new Date().toISOString(), 입력자ID: uid || '' });
  }
  window.W.removeRow = async (path, id) => {
    let ok = true;
    try { const db = await claude.use('db'); await db.doc(`${path}/${id}`).delete(); } catch { ok = false; }
    $$('#del-fail').forEach((p) => { p.hidden = ok; });
  };
  function bindForm(id, path, read) {
    $$('#' + id).forEach((f) => f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const row = read(new FormData(f));
      if (!row) { showMsg(id, 'bad'); return; }
      try { await save(path, row); showMsg(id, 'ok'); $$(`#${id} input`).forEach((i) => { if (i.type !== 'month' && i.type !== 'date') i.value = ''; }); }
      catch { showMsg(id, 'fail'); }
    }));
  }
  const n = (v) => (v === null || v === '' ? null : Number(v));
  bindForm('f-target', 'data/team/targets', (fd) => {
    const ym = String(fd.get('ym') || ''), g = String(fd.get('group') || ''), t = n(fd.get('target'));
    if (!/^\d{4}-\d{2}$/.test(ym) || !g || t == null || !(t >= 0)) return null;
    const fee = n(fd.get('fee'));
    return { 년월: ym, 목표그룹: g, 목표: Math.round(t), 수수료율: fee == null ? '' : Math.round(fee * 10) / 1000, 정산주기: String(fd.get('cycle') || '') };
  });
  bindForm('f-stock', 'data/team/stock_in', (fd) => {
    const d = String(fd.get('date') || ''), p = String(fd.get('product') || '').trim(), q = n(fd.get('qty'));
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || !p || q == null || !Number.isFinite(q) || q === 0) return null;
    return { 입고일: d, 상품명: p, 시즌: String(fd.get('season') || '').trim(), 차수: String(fd.get('round') || '').trim(), 수량: Math.round(q), 판매가: n(fd.get('price')) ?? '', 원가: n(fd.get('cost')) ?? '' };
  });
  bindForm('f-sponsor', 'data/team/sponsor', (fd) => {
    const d = String(fd.get('date') || ''), p = String(fd.get('product') || '').trim(), q = n(fd.get('qty'));
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || !p || q == null || !Number.isFinite(q) || q === 0) return null;
    return { 일자: d, 상품명: p, 수량: Math.round(q), 메모: String(fd.get('memo') || '').trim() };
  });

  const SETS = {
    home: [['판매처별 실적', 'month_channels'], ['일별 주문금액', 'daily'], ['최근 기록일', 'latest_day']],
    trend: [['기간별 주문금액', 'trend']],
    channels: [['판매처별 실적·정산', 'month_channels'], ['최근 12개월', 'group_month']],
    products: [['상품별 재고(필터)', 'inv_view'], ['상품별 재고(전체)', 'inventory'], ['월 상품 순위', 'month_products']],
    inputs: [['월 목표 전체', 'targets_all'], ['입고 입력', 'stock_new'], ['협찬 입력', 'sponsor_new']],
    checks: [['확인 필요 항목', 'checks'], ['업로드 기록', 'imports']],
    all: [['매출', 'sales'], ['반품', 'returns'], ['취소', 'cancels'], ['상품별 재고', 'inventory'], ['월 목표', 'targets_all'], ['입고(기존)', 'stock_hist'], ['입고(입력)', 'stock_new'], ['협찬(기존)', 'sponsor_hist'], ['협찬(입력)', 'sponsor_new'], ['판매처별 실적', 'month_channels'], ['확인 필요 항목', 'checks']],
  };
  const NAMES = { home: '홈', trend: '매출추이', channels: '채널정산', products: '상품재고', inputs: '입력내역', checks: '데이터점검', all: '전체데이터' };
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
        const cols = (d.columns && d.columns.length ? d.columns : [...new Set(rows.flatMap((r) => Object.keys(r)))]).filter((c) => c !== '입력자ID');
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
