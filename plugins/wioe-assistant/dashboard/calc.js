window.W = window.W || {};
window.W.won = (v) => (v === null || v === undefined || isNaN(v)) ? '—' : Math.round(v).toLocaleString('ko-KR');
window.W.num = (v, d = 0) => (v === null || v === undefined || isNaN(v)) ? '—' : Number(v).toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d });
window.W.LOW = 3;

dash.calc('targets_all', {
  title: '월 목표 (MD PLAN + 대시보드 입력)',
  description: 'MD PLAN 엑셀의 목표에, 대시보드에서 입력한 목표를 덮어씁니다. 같은 달·판매처는 가장 나중에 입력한 값이 쓰입니다.',
  inputs: ['targets_hist', 'targets_new'],
  fn: (hist, added) => {
    const m = new Map();
    for (const r of hist) m.set(r['년월'] + '|' + r['목표그룹'], { 년월: r['년월'], 목표그룹: r['목표그룹'], 목표: Number(r['목표']), 수수료율: r['수수료율'] == null ? null : Number(r['수수료율']), 정산주기: r['정산주기'] || '', 출처: 'MD PLAN' });
    const a = [...added].sort((x, y) => String(x['입력시각'] || '').localeCompare(String(y['입력시각'] || '')));
    for (const r of a) {
      if (!r['년월'] || !r['목표그룹'] || r['원장반영']) continue;
      m.set(r['년월'] + '|' + r['목표그룹'], { 년월: r['년월'], 목표그룹: r['목표그룹'], 목표: Number(r['목표']), 수수료율: r['수수료율'] === '' || r['수수료율'] == null ? null : Number(r['수수료율']), 정산주기: r['정산주기'] || '', 출처: '대시보드 입력' });
    }
    return [...m.values()].map((r) => ({ 키: r['년월'] + '|' + r['목표그룹'], ...r })).sort((x, y) => y['년월'].localeCompare(x['년월']) || y['목표'] - x['목표']);
  },
});

dash.calc('months', {
  title: '기록이 있는 달',
  inputs: ['sales'],
  fn: (sales) => [...new Set(sales.map((r) => r['년월']))].sort().reverse().map((ym) => ({ 년월: ym })),
});

dash.calc('month_channels', {
  title: '선택한 달의 판매처별 실적',
  description: '주문금액은 주문일 기준 합계(MD PLAN 실적과 같은 기준), 순매출은 같은 달의 취소·반품 금액을 뺀 값. 판매처는 원장 설정_판매처의 목표그룹으로 묶음(공홈/국내 = 자사몰 + ZVZO). 달성률 = 주문금액 ÷ 목표. 예상 정산액 = 순매출 × (1 − 수수료율).',
  inputs: ['sales', 'cancels', 'returns', 'targets_all'],
  fn: (sales, cancels, returns, targets) => {
    const grp = (r) => r['목표그룹'] || r['판매처'];
    const months = [...new Set(sales.map((r) => r['년월']))].sort();
    const month = dash.params().month || months[months.length - 1];
    const g = new Map();
    const get = (k) => { if (!g.has(k)) g.set(k, { 목표그룹: k, 주문금액: 0, 주문수량: 0, 취소금액: 0, 반품금액: 0 }); return g.get(k); };
    let last = '';
    for (const r of sales) if (r['년월'] === month) { const x = get(grp(r)); x.주문금액 += Number(r['금액']); x.주문수량 += Number(r['수량']); if (r['일자'] > last) last = r['일자']; }
    for (const r of cancels) if (r['년월'] === month) get(grp(r)).취소금액 += Number(r['금액']);
    for (const r of returns) if (r['년월'] === month) get(grp(r)).반품금액 += Number(r['금액']);
    const latestFee = new Map(), latestCycle = new Map();
    for (const t of [...targets].sort((a, b) => a['년월'].localeCompare(b['년월']))) {
      if (t['수수료율'] != null) latestFee.set(t['목표그룹'], t['수수료율']);
      if (t['정산주기']) latestCycle.set(t['목표그룹'], t['정산주기']);
    }
    const tm = new Map(targets.filter((t) => t['년월'] === month).map((t) => [t['목표그룹'], t]));
    for (const k of tm.keys()) get(k);
    const [yy, mm] = month.split('-').map(Number);
    const next = mm === 12 ? `${yy + 1}-01` : `${yy}-${String(mm + 1).padStart(2, '0')}`;
    const rows = [...g.values()].map((x) => {
      const t = tm.get(x.목표그룹);
      const fee = t && t['수수료율'] != null ? t['수수료율'] : (latestFee.has(x.목표그룹) ? latestFee.get(x.목표그룹) : null);
      const cyc = (t && t['정산주기']) || latestCycle.get(x.목표그룹) || '';
      const net = x.주문금액 - x.취소금액 - x.반품금액;
      return {
        ...x, 순매출: net, 목표: t ? t['목표'] : null,
        '달성률(%)': t && t['목표'] > 0 ? Math.round((x.주문금액 / t['목표']) * 1000) / 10 : null,
        '수수료율(%)': fee == null ? null : Math.round(fee * 1000) / 10,
        예상정산액: fee == null ? null : Math.round(net * (1 - fee)),
        정산주기: cyc || '미정',
        입금예정: cyc === '익월 10일' ? `${next}-10` : cyc === '3일 마다' ? '3일마다 수시' : '확인 필요',
      };
    }).sort((a, b) => b.주문금액 - a.주문금액);
    const sum = (k) => rows.reduce((s, r) => s + (r[k] || 0), 0);
    const target = sum('목표');
    const dim = new Date(yy, mm, 0).getDate();
    const isLatest = month === months[months.length - 1];
    const elapsed = last ? Number(last.slice(8, 10)) : 0;
    const remain = isLatest ? Math.max(0, dim - elapsed) : 0;
    const total = {
      목표그룹: '전체', 주문금액: sum('주문금액'), 주문수량: sum('주문수량'), 취소금액: sum('취소금액'), 반품금액: sum('반품금액'), 순매출: sum('순매출'),
      목표: target || null, '달성률(%)': target > 0 ? Math.round((sum('주문금액') / target) * 1000) / 10 : null,
      '수수료율(%)': null, 예상정산액: sum('예상정산액'), 정산주기: '', 입금예정: '',
      년월: month, 기준일: last, 남은일수: remain,
      필요일평균: remain > 0 && target > sum('주문금액') ? Math.round((target - sum('주문금액')) / remain) : (remain > 0 ? 0 : null),
    };
    return [total, ...rows];
  },
});

dash.calc('daily', {
  title: '선택한 달의 일별 주문금액',
  inputs: ['sales'],
  fn: (sales) => {
    const months = [...new Set(sales.map((r) => r['년월']))].sort();
    const month = dash.params().month || months[months.length - 1];
    const m = new Map();
    let last = '';
    for (const r of sales) if (r['년월'] === month) { const d = r['일자']; m.set(d, (m.get(d) || 0) + Number(r['금액'])); if (d > last) last = d; }
    const [yy, mm] = month.split('-').map(Number);
    const out = [];
    for (let d = 1; d <= new Date(yy, mm, 0).getDate(); d++) {
      const key = `${month}-${String(d).padStart(2, '0')}`;
      if (key > last) break;
      out.push({ 일자: key, 금액: m.get(key) || 0 });
    }
    return out;
  },
});

dash.calc('latest_day', {
  title: '최근 기록일 매출',
  description: '매출 기록에서 가장 최근 날짜의 주문금액과, 7일 전 같은 요일의 주문금액.',
  inputs: ['sales'],
  fn: (sales) => {
    const last = sales.reduce((m, r) => (r['일자'] > m ? r['일자'] : m), '');
    if (!last) return [];
    const d = new Date(last + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() - 7);
    const prev = d.toISOString().slice(0, 10);
    const amt = (day) => sales.filter((r) => r['일자'] === day).reduce((s, r) => s + Number(r['금액']), 0);
    const a = amt(last), b = amt(prev);
    return [{ 구분: '최근 기록일', 일자: last, 금액: a, '전주 대비(%)': b > 0 ? Math.round(((a - b) / b) * 1000) / 10 : null }, { 구분: '전주 같은 요일', 일자: prev, 금액: b, '전주 대비(%)': null }];
  },
});

dash.calc('channels', {
  title: '판매처 목록',
  inputs: ['sales'],
  fn: (sales) => {
    const c = new Map();
    for (const r of sales) c.set(r['판매처'], (c.get(r['판매처']) || 0) + 1);
    return [...c.entries()].sort((a, b) => b[1] - a[1]).map(([k, n]) => ({ 판매처: k, 건수: n }));
  },
});

dash.calc('trend', {
  title: '기간별 주문금액',
  description: '선택한 단위(일·주·월)와 판매처로 묶은 주문금액. 일 단위는 최근 60일, 주 단위는 최근 26주. 주차는 일요일 시작, 달이 바뀌면 새로 1주.',
  inputs: ['sales'],
  fn: (sales) => {
    const p = dash.params();
    const gran = p.gran || '월';
    const ch = p.ch || '';
    const m = new Map();
    for (const r of sales) {
      if (ch && r['판매처'] !== ch) continue;
      const key = gran === '일' ? r['일자'] : gran === '주' ? `${r['년월']} ${r['주차']}` : r['년월'];
      if (!m.has(key)) m.set(key, { 기간: key, 시작일: r['일자'], 금액: 0, 수량: 0 });
      const x = m.get(key);
      x.금액 += Number(r['금액']); x.수량 += Number(r['수량']);
      if (r['일자'] < x.시작일) x.시작일 = r['일자'];
    }
    let rows = [...m.values()].sort((a, b) => a.시작일.localeCompare(b.시작일));
    if (gran === '일') {
      const last = rows.length ? rows[rows.length - 1].시작일 : '';
      const d = new Date(last + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() - 59);
      const from = d.toISOString().slice(0, 10);
      rows = rows.filter((r) => r.시작일 >= from);
    }
    if (gran === '주') rows = rows.slice(-26);
    return rows;
  },
});

dash.calc('group_month', {
  title: '최근 12개월 판매처별 주문금액',
  inputs: ['sales'],
  fn: (sales) => {
    const grp = (r) => r['목표그룹'] || r['판매처'];
    const months = [...new Set(sales.map((r) => r['년월']))].sort().slice(-12);
    const set = new Set(months);
    const g = new Map();
    for (const r of sales) {
      if (!set.has(r['년월'])) continue;
      const k = grp(r);
      if (!g.has(k)) { const o = { 목표그룹: k, 합계: 0 }; months.forEach((ym) => { o[ym] = 0; }); g.set(k, o); }
      const o = g.get(k); o[r['년월']] += Number(r['금액']); o.합계 += Number(r['금액']);
    }
    return [...g.values()].sort((a, b) => b.합계 - a.합계);
  },
});

dash.calc('seasons', {
  title: '시즌 목록',
  inputs: ['stock_hist', 'stock_new'],
  fn: (hist, added) => {
    const s = [];
    for (const r of [...hist, ...added.filter((x) => !x['원장반영'])]) if (r['시즌'] && !s.includes(r['시즌'])) s.push(r['시즌']);
    return s.reverse().map((x) => ({ 시즌: x }));
  },
});

dash.calc('inventory', {
  title: '상품별 재고',
  description: '현재고 = 총입고 − 판매 + 반품 + 취소 − 협찬 (기존 판매데이터.xlsx 시즌 시트와 같은 식). 판매·반품·취소는 매출 기록 전체에서 상품명으로 셉니다. 소진율 = 1 − 현재고 ÷ 총입고, 반품률 = 반품 ÷ 판매, 마크업 = 판매가 ÷ 원가 ÷ 1.1.',
  inputs: ['stock_hist', 'stock_new', 'sponsor_hist', 'sponsor_new', 'sales', 'cancels', 'returns', 'products', 'season_sheet'],
  fn: (stockHist, stockNew, sponsorHist, sponsorNew, sales, cancels, returns, products, seasonSheet) => {
    const p = new Map();
    const get = (name) => { if (!p.has(name)) p.set(name, { 상품명: name, 시즌: '', 판매가: null, 원가: null, 입고: 0, 차수: [], 판매: 0, 판매금액: 0, 반품: 0, 취소: 0, 협찬: 0, 시트판매: null }); return p.get(name); };
    for (const r of products) { const x = get(r['상품명']); x.시즌 = r['시즌']; x.판매가 = r['판매가']; x.원가 = r['원가']; }
    for (const r of stockHist) { const x = get(r['상품명']); x.입고 += Number(r['수량']); x.차수.push(`${r['차수']} ${r['수량']}`); if (!x.시즌) x.시즌 = r['시즌']; }
    for (const r of stockNew) {
      if (!r['상품명'] || r['원장반영']) continue;
      const x = get(r['상품명']); x.입고 += Number(r['수량'] || 0); x.차수.push(`${r['차수'] || '추가'} ${r['수량']}`);
      if (r['시즌']) x.시즌 = r['시즌'];
      if (r['판매가'] !== '' && r['판매가'] != null) x.판매가 = Number(r['판매가']);
      if (r['원가'] !== '' && r['원가'] != null) x.원가 = Number(r['원가']);
    }
    for (const r of [...sponsorHist, ...sponsorNew.filter((x) => !x['원장반영'])]) if (r['상품명']) get(r['상품명']).협찬 += Number(r['수량'] || 0);
    for (const r of sales) if (p.has(r['상품명'])) { const x = p.get(r['상품명']); x.판매 += Number(r['수량']); x.판매금액 += Number(r['금액']); }
    for (const r of cancels) if (p.has(r['상품명'])) p.get(r['상품명']).취소 += Number(r['수량']);
    for (const r of returns) if (p.has(r['상품명'])) p.get(r['상품명']).반품 += Number(r['수량']);
    for (const r of seasonSheet) if (p.has(r['상품명'])) p.get(r['상품명']).시트판매 = Number(r['시트 판매 합계']);
    return [...p.values()].filter((x) => x.입고 > 0).map((x) => {
      const stock = x.입고 - x.판매 + x.반품 + x.취소 - x.협찬;
      return {
        상품명: x.상품명, 시즌: x.시즌, 판매가: x.판매가, 원가: x.원가 == null ? null : Math.round(x.원가),
        마크업: x.판매가 && x.원가 ? Math.round((x.판매가 / x.원가 / 1.1) * 100) / 100 : null,
        입고차수: x.차수.join(' · '), 총입고: x.입고, 판매: x.판매, 반품: x.반품, 취소: x.취소, 협찬: x.협찬, 현재고: stock,
        '소진율(%)': Math.round((1 - stock / x.입고) * 1000) / 10,
        '반품률(%)': x.판매 > 0 ? Math.round((x.반품 / x.판매) * 1000) / 10 : null,
        판매금액: x.판매금액, '시트 판매 합계': x.시트판매,
        '시트와 차이': x.시트판매 == null ? null : x.판매 - x.시트판매,
      };
    });
  },
});

dash.calc('month_products', {
  title: '선택한 달의 상품 순위',
  inputs: ['sales'],
  fn: (sales) => {
    const months = [...new Set(sales.map((r) => r['년월']))].sort();
    const month = dash.params().month || months[months.length - 1];
    const m = new Map(); let total = 0;
    for (const r of sales) if (r['년월'] === month) {
      if (!m.has(r['상품명'])) m.set(r['상품명'], { 상품명: r['상품명'], 수량: 0, 금액: 0 });
      const x = m.get(r['상품명']); x.수량 += Number(r['수량']); x.금액 += Number(r['금액']); total += Number(r['금액']);
    }
    return [...m.values()].sort((a, b) => b.금액 - a.금액).slice(0, 15).map((x, i) => ({ 순위: i + 1, ...x, '비중(%)': total > 0 ? Math.round((x.금액 / total) * 1000) / 10 : 0 }));
  },
});

dash.calc('checks', {
  title: '데이터 점검 목록',
  description: '매출 기록·상품 목록·시즌 시트·MD PLAN을 서로 대조해 확인이 필요한 항목을 찾습니다.',
  inputs: ['sales', 'products', 'stock_new', 'targets_hist', 'inventory'],
  fn: (sales, products, stockNew, targetsHist, inventory) => {
    const out = [];
    const add = (구분, 대상, 내용, 건수) => out.push({ 번호: out.length + 1, 구분, 대상, 내용, 건수 });
    const known = new Set([...products.map((r) => r['상품명']), ...stockNew.map((r) => r['상품명'])]);
    const cnt = new Map();
    for (const r of sales) cnt.set(r['상품명'], (cnt.get(r['상품명']) || 0) + 1);
    const SIZES = new Set(['FREE', 'S', 'M', 'L', 'XS', 'XL']);
    for (const [name, n] of cnt) {
      const parts = name.split('_');
      const last = parts[parts.length - 1];
      const why = [];
      if (!known.has(name)) why.push('상품 목록에 없는 이름');
      if (parts.length >= 3 && parts[parts.length - 1].toUpperCase() === parts[parts.length - 2].toUpperCase()) why.push('같은 표기가 두 번 반복');
      else if (parts.length >= 4 && parts[parts.length - 2] === parts[parts.length - 3]) why.push('색상이 두 번 반복');
      if (SIZES.has(last.toUpperCase()) && last !== last.toUpperCase()) why.push('사이즈가 소문자');
      if (!SIZES.has(last.toUpperCase())) why.push('사이즈 표기가 없음');
      if (why.length) add('상품명 확인', name, why.join(', '), n);
    }
    for (const r of products) if (r['판매가'] == null || r['원가'] == null) add('상품 정보 누락', r['상품명'], (r['판매가'] == null ? '판매가 ' : '') + (r['원가'] == null ? '원가 ' : '') + '없음', 1);
    const zero = sales.filter((r) => Number(r['금액']) <= 0);
    if (zero.length) add('금액 확인', '금액이 0원 이하인 주문', '협찬·교환 등으로 0원 처리된 건인지 확인', zero.length);
    const noNo = sales.filter((r) => !r['주문번호']);
    if (noNo.length) add('주문번호 없음', '주문번호가 빈 주문', '중복 판정이 날짜·상품으로만 이뤄짐', noNo.length);
    const grp = (r) => r['목표그룹'] || r['판매처'];
    const act = new Map();
    for (const r of sales) { const k = r['년월'] + '|' + grp(r); act.set(k, (act.get(k) || 0) + Number(r['금액'])); }
    for (const t of targetsHist) {
      if (t['MD PLAN 실적'] == null) continue;
      const v = act.get(t['년월'] + '|' + t['목표그룹']) || 0;
      const d = v - Number(t['MD PLAN 실적']);
      if (Math.abs(d) >= 1) add('MD PLAN 실적 차이', `${t['년월']} ${t['목표그룹']}`, `MD PLAN ${Number(t['MD PLAN 실적']).toLocaleString('ko-KR')}원, 매출 기록 ${v.toLocaleString('ko-KR')}원 (차이 ${d.toLocaleString('ko-KR')}원)`, 1);
    }
    for (const r of inventory) {
      if (r['현재고'] < 0) add('재고 음수', r['상품명'], `현재고 ${r['현재고']} — 입고 차수나 협찬 수량 누락 가능`, 1);
      if (r['시트와 차이'] != null && r['시트와 차이'] !== 0) add('시즌 시트 판매 차이', r['상품명'], `시즌 시트 ${r['시트 판매 합계']}개, 매출 기록 ${r['판매']}개`, Math.abs(r['시트와 차이']));
    }
    return out;
  },
});

dash.calc('inv_view', {
  title: '상품별 재고 (선택한 시즌·검색·재고 부족 필터 적용)',
  description: '상품별 재고에 화면의 시즌, 상품명 검색, 재고 부족(현재고 3개 이하) 필터를 적용한 목록.',
  inputs: ['inventory'],
  fn: (inventory) => {
    const p = dash.params();
    const q = String(p.q || '').toLowerCase();
    return inventory.filter((r) => (!p.season || r['시즌'] === p.season) && (!q || r['상품명'].toLowerCase().includes(q)) && (!p.low || r['현재고'] <= 3))
      .sort((a, b) => a['현재고'] - b['현재고'] || a['상품명'].localeCompare(b['상품명']));
  },
});

dash.calc('inv_summary', {
  title: '재고 요약 (필터 적용)',
  description: '필터를 적용한 상품 수, 현재고 합계, 현재고 3개 이하인 상품 수.',
  inputs: ['inv_view'],
  fn: (rows) => [{ 상품수: rows.length, 현재고합계: rows.reduce((s, r) => s + r['현재고'], 0), 부족상품수: rows.filter((r) => r['현재고'] <= 3).length }],
});

dash.calc('check_summary', {
  title: '확인 필요 항목 수',
  inputs: ['checks'],
  fn: (rows) => [{ 건수: rows.length }],
});
