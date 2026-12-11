/* 레시피 엔진 (화면용). scripts/recipe_engine.py와 같은 규칙으로 계산한다. 의존성 없음 — 브라우저·node 모두.
 * 대시보드 구성(위젯)의 숫자는 이 엔진이 원장 사본으로 계산하고, Claude는 같은 규칙의 파이썬 엔진으로 미리보기·검산한다.
 *
 * 사용: const data = RecipeEngine.prepare({매출, 반품, 취소, 입고, 협찬, 월목표, 상품}, {month: '2026-11'})  // 각 값은 행 배열, month는 기준 월(없으면 최신)
 *       const rows = RecipeEngine.run(recipe, data, glossary)
 *
 * 숫자가 없으면 NaN, 글자가 없으면 null. 파이썬(pandas)과 맞춘 규칙:
 *  - 묶기 결과는 기준 값 순서로 정렬 (빈 값은 맨 뒤), 나란히(바깥 결합)도 기준 값 순서
 *  - 합계는 빈 값을 건너뜀(모두 비면 0), 평균·최대·최소는 모두 비면 NaN, 마지막은 비지 않은 마지막 값
 *  - 정렬은 안정 정렬, 빈 값은 오름·내림 모두 맨 뒤
 *  - 결과계산의 나누기: 0으로 나누면 값 없음
 */
(function (root) {
  'use strict';
  const DAY = 86400000;
  const isNum = (v) => typeof v === 'number';
  const missing = (v) => v === null || v === undefined || (isNum(v) && Number.isNaN(v));
  const num = (v) => (missing(v) || v === '' ? NaN : Number(v));

  // ---------- 날짜 ----------
  function parseDay(s) {
    if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(s)) return null;
    const [y, m, d] = s.slice(0, 10).split('-').map(Number);
    return Date.UTC(y, m - 1, d) / DAY;
  }
  const dateOf = (n) => new Date(n * DAY);
  const ymd = (n) => dateOf(n).toISOString().slice(0, 10);
  const ym = (n) => ymd(n).slice(0, 7);
  const dow = (n) => (dateOf(n).getUTCDay() + 6) % 7; // 월=0
  function prevMonth(n) { // pandas DateOffset(months=1): 연·월만 씀
    const d = dateOf(n); let y = d.getUTCFullYear(), m = d.getUTCMonth() - 1;
    if (m < 0) { m = 11; y -= 1; }
    return { y, m: m + 1 };
  }

  // ---------- 값 비교 (pandas 정렬과 같게) ----------
  function cmp(a, b) {
    const ma = missing(a), mb = missing(b);
    if (ma || mb) return ma && mb ? 0 : ma ? 1 : -1;
    if (isNum(a) && isNum(b)) return a < b ? -1 : a > b ? 1 : 0;
    const sa = String(a), sb = String(b);
    return sa < sb ? -1 : sa > sb ? 1 : 0;
  }
  function cmpTuple(a, b) {
    for (let i = 0; i < a.length; i++) { const c = cmp(a[i], b[i]); if (c) return c; }
    return 0;
  }
  function sortRows(rows, cols, asc = true) {
    const idx = rows.map((r, i) => i);
    idx.sort((i, j) => {
      for (const c of cols) {
        const a = rows[i][c], b = rows[j][c];
        const ma = missing(a), mb = missing(b);
        if (ma || mb) { if (ma && mb) continue; return ma ? 1 : -1; } // 빈 값은 항상 뒤
        const v = cmp(a, b);
        if (v) return asc ? v : -v;
      }
      return i - j;
    });
    return idx.map((i) => rows[i]);
  }
  const keyStr = (vals) => JSON.stringify(vals.map((v) => (missing(v) ? null : v)));

  // ---------- 준비 ----------
  function prepare(raw, opts = {}) {
    const products = raw['상품'].map((r) => ({ 상품명: r['상품명'], 시즌: r['시즌'], 판매가: r['판매가'], 원가: r['원가'] }));
    const pmap = new Map();
    for (const p of products) if (!pmap.has(p['상품명'])) pmap.set(p['상품명'], p);
    const t = {};
    for (const name of ['매출', '반품', '취소', '입고', '협찬', '월목표', '상품']) {
      let rows = (name === '상품' ? products : raw[name]).map((r) => ({ ...r }));
      if (name === '입고' || name === '협찬') rows.forEach((r) => { const v = num(r['수량']); r['수량'] = Number.isNaN(v) ? 0 : v; });
      const has = new Set(rows.length ? Object.keys(rows[0]) : []);
      if (has.has('상품명') && name !== '상품') {
        const add = ['시즌', '판매가', '원가'].filter((c) => !has.has(c));
        rows.forEach((r) => { const p = pmap.get(r['상품명']); for (const c of add) r[c] = p ? p[c] : (c === '시즌' ? null : NaN); });
      }
      if (has.has('상품명')) {
        rows.forEach((r) => {
          const x = String(r['상품명']).split('_');
          r['스타일'] = x.length >= 3 ? x.slice(0, -2).join('_') : x[0];
          r['색상'] = x.length >= 3 ? x[x.length - 2] : x.length === 2 ? x[1] : '';
          r['사이즈'] = x.length >= 3 ? x[x.length - 1].toUpperCase() : '';
        });
      }
      if (has.has('일자')) {
        rows.forEach((r) => {
          const d = parseDay(r['일자']);
          r._d = d;
          r['주'] = d === null ? null : ymd(d - ((dow(d) + 1) % 7));
          r['요일'] = d === null ? '' : '월화수목금토일'[dow(d)];
          if (!has.has('년월')) r['년월'] = d === null ? null : ym(d);
        });
      }
      const cols = new Set(rows.length ? Object.keys(rows[0]) : []);
      t[name] = { rows, cols };
    }
    let ref = -Infinity, refIn = -Infinity;
    for (const r of t['매출'].rows) {
      if (r._d === null) continue;
      if (r._d > ref) ref = r._d;
      if (opts.month && ym(r._d) === opts.month && r._d > refIn) refIn = r._d;
    }
    if (refIn > -Infinity) ref = refIn;
    if (ref === -Infinity) { const n = new Date(); ref = Date.UTC(n.getFullYear(), n.getMonth(), n.getDate()) / DAY; }
    const d = dateOf(ref);
    const days = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
    return { t, ref, vars: { 이번달일수: days, 경과일수: d.getUTCDate(), 남은일수: days - d.getUTCDate() } };
  }

  // ---------- 계산식 ----------
  const FN = new Set(['최대', '최소', '반올림']);
  function parseExpr(src) {
    const toks = []; let i = 0;
    while (i < src.length) {
      const c = src[i];
      if (/\s/.test(c)) { i++; continue; }
      if ('+-*/(),'.includes(c)) { toks.push({ t: c }); i++; continue; }
      if (/[0-9.]/.test(c)) { let j = i; while (j < src.length && /[0-9.]/.test(src[j])) j++; toks.push({ t: 'n', v: Number(src.slice(i, j)) }); i = j; continue; }
      if (/[\p{L}_]/u.test(c)) { let j = i; while (j < src.length && /[\p{L}\p{N}_]/u.test(src[j])) j++; toks.push({ t: 'id', v: src.slice(i, j) }); i = j; continue; }
      throw new Error('계산식에 쓸 수 없는 표현');
    }
    let p = 0;
    const peek = () => toks[p], eat = (t) => { if (!toks[p] || toks[p].t !== t) throw new Error('계산식에 쓸 수 없는 표현'); return toks[p++]; };
    function expr() { let n = term(); while (peek() && '+-'.includes(peek().t)) { const op = toks[p++].t; n = { op, a: n, b: term() }; } return n; }
    function term() { let n = unary(); while (peek() && '*/'.includes(peek().t)) { const op = toks[p++].t; n = { op, a: n, b: unary() }; } return n; }
    function unary() { if (peek() && peek().t === '-') { p++; return { op: 'neg', a: unary() }; } return atom(); }
    function atom() {
      const k = peek(); if (!k) throw new Error('계산식에 쓸 수 없는 표현');
      if (k.t === 'n') { p++; return { num: k.v }; }
      if (k.t === '(') { p++; const n = expr(); eat(')'); return n; }
      if (k.t === 'id') {
        p++;
        if (peek() && peek().t === '(') {
          if (!FN.has(k.v)) throw new Error('계산식에 쓸 수 없는 표현');
          p++; const args = [];
          if (peek().t !== ')') { args.push(expr()); while (peek().t === ',') { p++; args.push(expr()); } }
          eat(')'); return { fn: k.v, args };
        }
        return { name: k.v };
      }
      throw new Error('계산식에 쓸 수 없는 표현');
    }
    const tree = expr(); if (p !== toks.length) throw new Error('계산식에 쓸 수 없는 표현');
    return tree;
  }
  function roundHalfEven(x, n = 0) {
    if (Number.isNaN(x)) return x;
    const f = 10 ** n, y = x * f, r = Math.round(y);
    return (Math.abs(y % 1) === 0.5 ? 2 * Math.round(y / 2) : r) / f;
  }
  function evalExpr(node, env) {
    if ('num' in node) return node.num;
    if ('name' in node) { if (!(node.name in env)) throw new Error(`계산식에 모르는 이름: ${node.name}`); return num(env[node.name]); }
    if (node.fn) {
      const a = node.args.map((x) => evalExpr(x, env));
      if (node.fn === '최대') return Number.isNaN(a[0]) ? NaN : Math.max(a[0], a[1]);
      if (node.fn === '최소') return Number.isNaN(a[0]) ? NaN : Math.min(a[0], a[1]);
      return roundHalfEven(a[0], a[1] || 0);
    }
    if (node.op === 'neg') return -evalExpr(node.a, env);
    const a = evalExpr(node.a, env), b = evalExpr(node.b, env);
    if (node.op === '+') return a + b;
    if (node.op === '-') return a - b;
    if (node.op === '*') return a * b;
    return b === 0 ? NaN : a / b;
  }
  function checkNames(node, names) {
    if ('name' in node && !names.has(node.name)) throw new Error(`계산식에 모르는 이름: ${node.name}`);
    for (const k of ['a', 'b']) if (node[k]) checkNames(node[k], names);
    if (node.args) node.args.forEach((x) => checkNames(x, names));
  }

  // ---------- 기간·걸러내기 ----------
  function periodFilter(rows, cols, per, data) {
    if (!per || per['종류'] === '전체') return rows;
    const ref = data.ref, k = per['종류'], hasD = cols.has('_d');
    const refYm = ym(ref), pm = prevMonth(ref), pmYm = `${pm.y}-${String(pm.m).padStart(2, '0')}`;
    if (k === '기준월까지') return rows.filter((r) => r['년월'] !== null && r['년월'] <= refYm);
    if (['이번달', '지난달', '지난달같은기간', '달'].includes(k) && !hasD) {
      const want = k === '이번달' ? refYm : k === '달' ? per['값'] : pmYm;
      return rows.filter((r) => r['년월'] === want);
    }
    if (!hasD) throw new Error(`이 데이터에는 일자가 없어 기간 '${k}'을 쓸 수 없어요`);
    const ok = (f) => rows.filter((r) => r._d !== null && f(r._d));
    if (k === '최근') return ok((d) => d > ref - per['일'] && d <= ref);
    if (k === '이번달') return ok((d) => ym(d) === refYm);
    if (k === '지난달') return ok((d) => ym(d) === pmYm);
    if (k === '지난달같은기간') { const day = dateOf(ref).getUTCDate(); return ok((d) => ym(d) === pmYm && dateOf(d).getUTCDate() <= day); }
    if (k === '달') return rows.filter((r) => r['년월'] === per['값']);
    if (k === '범위') { const a = parseDay(per['시작']), b = parseDay(per['끝']); return ok((d) => d >= a && d <= b); }
    if (k === '이번주') { const s = ref - ((dow(ref) + 1) % 7); return ok((d) => d >= s && d <= ref); }
    throw new Error(`모르는 기간: ${k}`);
  }
  const OPS = { 이상: (a, b) => a >= b, 이하: (a, b) => a <= b, 초과: (a, b) => a > b, 미만: (a, b) => a < b };
  function applyFilters(rows, fs) {
    for (const f of fs || []) {
      const c = f['열'];
      if ('값' in f) { const vs = Array.isArray(f['값']) ? f['값'] : [f['값']]; rows = rows.filter((r) => vs.some((v) => v === r[c])); }
      for (const k of Object.keys(OPS)) if (k in f) rows = rows.filter((r) => !missing(r[c]) && OPS[k](r[c], f[k]));
      if ('포함' in f) { const w = String(f['포함']).toLowerCase(); rows = rows.filter((r) => !missing(r[c]) && String(r[c]).toLowerCase().includes(w)); }
    }
    return rows;
  }

  // ---------- 계산(집계) ----------
  function agg(rows, col, how) {
    if (how === '개수') return rows.length;
    const vals = rows.map((r) => r[col]);
    const present = vals.filter((v) => !missing(v));
    if (how === '고유개수') return new Set(present.map((v) => (isNum(v) ? 'n' + v : 's' + v))).size;
    if (how === '마지막') return present.length ? present[present.length - 1] : NaN;
    const ns = present.map(Number);
    if (how === '합계') return ns.reduce((s, v) => s + v, 0);
    if (!ns.length) return NaN;
    if (how === '평균') return ns.reduce((s, v) => s + v, 0) / ns.length;
    if (how === '최대') return ns.reduce((m, v) => (v > m ? v : m), -Infinity);
    if (how === '최소') return ns.reduce((m, v) => (v < m ? v : m), Infinity);
    throw new Error(`모르는 계산: ${how}`);
  }
  function groupBy(rows, keys) {
    const m = new Map();
    for (const r of rows) {
      const kv = keys.map((k) => r[k]);
      const s = keyStr(kv);
      if (!m.has(s)) m.set(s, { kv: kv.map((v) => (missing(v) ? (isNum(v) ? NaN : null) : v)), rows: [] });
      m.get(s).rows.push(r);
    }
    return [...m.values()].sort((a, b) => cmpTuple(a.kv, b.kv));
  }
  function aggregate(rows, keys, aggs) {
    const ents = Object.entries(aggs || {});
    if (!keys.length) {
      const row = {};
      for (const [n, [c, h]] of ents) row[n] = h === '개수' ? rows.length : rows.length ? agg(rows, c, h) : 0;
      return [row];
    }
    return groupBy(rows, keys).map((g) => {
      const row = {}; keys.forEach((k, i) => (row[k] = g.kv[i]));
      for (const [n, [c, h]] of ents) row[n] = agg(g.rows, c, h);
      return row;
    });
  }
  function outerMerge(a, b, keys) {
    const m = new Map();
    const put = (rows) => rows.forEach((r) => { const s = keyStr(keys.map((k) => r[k])); m.set(s, { ...(m.get(s) || {}), ...r }); });
    put(a); put(b);
    return [...m.values()].sort((x, y) => cmpTuple(keys.map((k) => x[k]), keys.map((k) => y[k])));
  }
  const clone = (x) => JSON.parse(JSON.stringify(x));

  // 용어 위에 덧붙인 항목: 걸러내기·결과거르기는 이어 붙이고, 계산·행계산·결과계산은 합치고, 나머지는 바꿈 (recipe_engine.merge_term과 같음)
  function mergeTerm(base, over) {
    for (const [k, v] of Object.entries(over)) {
      if (k === '용어') continue;
      if (['걸러내기', '결과거르기'].includes(k) && Array.isArray(base[k]) && Array.isArray(v)) base[k] = base[k].concat(v);
      else if (['계산', '행계산', '결과계산'].includes(k) && base[k] && typeof base[k] === 'object' && !Array.isArray(base[k]) && v && typeof v === 'object' && !Array.isArray(v)) base[k] = { ...base[k], ...v };
      else base[k] = v;
    }
    return base;
  }

  function run(recipe, data, glossary = {}) {
    let r = recipe;
    if ('용어' in r) {
      if (!(r['용어'] in glossary)) throw new Error(`용어집에 없는 용어: ${r['용어']}`);
      const base = mergeTerm(clone(glossary[r['용어']]), r);
      return run(base, data, glossary);
    }
    const keys = r['묶기'] || [];
    if (keys.length > 2) throw new Error('묶기는 두 개까지');
    let df, outCols;
    const addCols = (names) => { for (const n of names) if (!outCols.includes(n)) outCols.push(n); };
    if (r['나란히']) {
      let out = null, cols = new Set(keys);
      for (const [name, sub0] of Object.entries(r['나란히'])) {
        const sub = clone(sub0); sub._하위 = true;
        if (!sub['묶기고정']) sub['묶기'] = keys;
        if (!sub['기간고정'] && r['기간']) sub['기간'] = r['기간'];
        if (r['걸러내기']) {
          const have = '데이터' in sub ? data.t[sub['데이터']].cols : new Set();
          sub['걸러내기'] = (sub['걸러내기'] || []).concat(r['걸러내기'].filter((f) => have.has(f['열'])));
        }
        if (sub['다시묶기'] && sub['다시묶기']['묶기'] === '바깥') sub['다시묶기'] = { ...sub['다시묶기'], 묶기: keys };
        const raw = run(sub, data, glossary);
        const ren = (c) => (keys.includes(c) ? c : name + c);
        raw.columns.forEach((c) => cols.add(ren(c)));
        const res = raw.map((row) => { const o = {}; for (const [c, v] of Object.entries(row)) o[ren(c)] = v; return o; });
        if (!keys.length) out = out === null ? res : [{ ...out[0], ...res[0] }];
        else out = out === null ? res : outerMerge(out, res, keys);
      }
      df = out.map((row) => { const o = {}; for (const c of cols) o[c] = missing(row[c]) ? 0 : row[c]; return o; });
      outCols = [...cols];
      r = { ...r }; delete r['걸러내기'];
    } else {
      if (!(r['데이터'] in data.t)) throw new Error(`모르는 데이터: ${r['데이터']}`);
      const tbl = data.t[r['데이터']];
      let rows = tbl.rows, cols = tbl.cols;
      if (r['행계산']) {
        rows = rows.map((x) => ({ ...x })); cols = new Set(cols);
        for (const [n, ex] of Object.entries(r['행계산'])) {
          const tree = parseExpr(ex); checkNames(tree, cols);
          rows.forEach((x) => (x[n] = evalExpr(tree, x))); cols.add(n);
        }
      }
      for (const f of r['걸러내기'] || []) if (!cols.has(f['열'])) throw new Error(`모르는 열: ${f['열']}`);
      for (const k of keys) if (!cols.has(k)) throw new Error(`모르는 열: ${k}`);
      rows = periodFilter(rows, cols, r['기간'], data);
      rows = applyFilters(rows, r['걸러내기']);
      if (cols.has('_d')) rows = sortRows(rows, ['_d']);
      else if (cols.has('년월')) rows = sortRows(rows, ['년월']);
      df = aggregate(rows, keys, r['계산']);
      outCols = [...keys, ...Object.keys(r['계산'] || {})];
    }
    for (const [n, ex] of Object.entries(r['결과계산'] || {})) {
      const tree = parseExpr(ex);
      checkNames(tree, new Set([...Object.keys(data.vars), ...outCols]));
      df.forEach((row) => (row[n] = evalExpr(tree, { ...data.vars, ...row })));
      addCols([n]);
    }
    if (keys.includes('상품명') && !r._하위) {
      const info = new Map();
      for (const p of data.t['상품'].rows) if (!info.has(p['상품명'])) info.set(p['상품명'], p);
      const add = ['시즌', '판매가', '원가', '스타일', '색상', '사이즈'].filter((c) => !outCols.includes(c));
      addCols(add);
      df.forEach((row) => { const p = info.get(row['상품명']); for (const c of add) row[c] = p ? p[c] : null; });
    }
    const tkey = keys.find((k) => ['일자', '주', '년월'].includes(k));
    const other = tkey ? keys.filter((k) => k !== tkey) : [];
    if (tkey) df = sortRows(df, [...other, tkey]);
    else if (r['정렬']) df = sortRows(df, [r['정렬']['열']], r['정렬']['내림'] === false);
    const byGroup = (fn) => { // 묶음(other)별로 차례대로 fn(행들)
      const m = new Map(); df.forEach((row) => { const s = keyStr(other.map((k) => row[k])); if (!m.has(s)) m.set(s, []); m.get(s).push(row); });
      for (const g of m.values()) fn(g);
    };
    addCols((r['구성비'] || []).map((c) => c + '구성비'));
    addCols((r['누적'] || []).map((c) => c + '누적'));
    if (r['전기대비']) addCols([r['전기대비'] + '전기대비']);
    if (r['이동평균']) addCols([r['이동평균']['열'] + '이동평균']);
    for (const c of r['구성비'] || []) {
      if (tkey) {
        const tot = new Map(); df.forEach((row) => { const v = num(row[c]); tot.set(row[tkey], (tot.get(row[tkey]) || 0) + (Number.isNaN(v) ? 0 : v)); });
        df.forEach((row) => (row[c + '구성비'] = num(row[c]) / tot.get(row[tkey]) * 100));
      } else {
        const tot = df.reduce((s, row) => s + (Number.isNaN(num(row[c])) ? 0 : num(row[c])), 0);
        df.forEach((row) => (row[c + '구성비'] = num(row[c]) / tot * 100));
      }
    }
    for (const c of r['누적'] || []) byGroup((g) => { let s = 0; g.forEach((row) => { const v = num(row[c]); if (Number.isNaN(v)) row[c + '누적'] = NaN; else { s += v; row[c + '누적'] = s; } }); });
    if (r['전기대비']) {
      const c = r['전기대비'];
      byGroup((g) => g.forEach((row, i) => { const prev = i ? num(g[i - 1][c]) : NaN; row[c + '전기대비'] = prev === 0 || Number.isNaN(prev) ? NaN : (num(row[c]) / prev - 1) * 100; }));
    }
    if (r['이동평균']) {
      const c = r['이동평균']['열'], w = r['이동평균']['창'];
      byGroup((g) => g.forEach((row, i) => {
        const win = g.slice(Math.max(0, i - w + 1), i + 1).map((x) => num(x[c])).filter((v) => !Number.isNaN(v));
        row[c + '이동평균'] = win.length ? win.reduce((s, v) => s + v, 0) / win.length : NaN;
      }));
    }
    df = applyFilters(df, r['결과거르기']);
    if (r['다시묶기']) {
      const k2 = r['다시묶기']['묶기'] || [];
      if (!k2.length) {
        const row = {};
        for (const [n, [c, h]] of Object.entries(r['다시묶기']['계산'])) row[n] = h === '개수' ? df.length : agg(df, c, h);
        df = [row];
        outCols = Object.keys(r['다시묶기']['계산']);
      } else df = aggregate(df, k2, r['다시묶기']['계산']);
      outCols = [...k2, ...Object.keys(r['다시묶기']['계산'])];
    }
    if (r['정렬']) df = sortRows(df, [r['정렬']['열']], r['정렬']['내림'] === false);
    if (r['상위']) {
      const n = r['상위'];
      if (tkey) {
        const col = r['상위기준'] || Object.keys(r['계산'] || {})[0];
        const sums = groupBy(df, other).map((g) => ({ s: keyStr(g.kv), v: agg(g.rows, col, '합계') }));
        const top = new Set(sums.map((x, i) => ({ ...x, i })).sort((a, b) => b.v - a.v || a.i - b.i).slice(0, n).map((x) => x.s));
        df = df.filter((row) => top.has(keyStr(other.map((k) => row[k]))));
      } else {
        const rest = df.slice(n); df = df.slice(0, n);
        if (r['기타묶기'] && rest.length) {
          const row = {};
          for (const c of Object.keys(df[0] || {})) if (!keys.includes(c) && isNum(df[0][c])) row[c] = rest.reduce((s, x) => s + (Number.isNaN(num(x[c])) ? 0 : num(x[c])), 0);
          keys.forEach((k) => (row[k] = '기타')); df.push(row);
        }
      }
    }
    df.columns = outCols;
    return df;
  }

  const api = { prepare, run, parseExpr, mergeTerm };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.RecipeEngine = api;
})(typeof self !== 'undefined' ? self : this);
