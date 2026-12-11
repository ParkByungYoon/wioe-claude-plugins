// JS 엔진(recipe.js)으로 같은 레시피를 실행해 js_*.json으로 저장
const fs = require('fs'), path = require('path');
const E = require(path.join(__dirname, '../../plugins/wioe-assistant/dashboard/recipe.js'));
const D = process.argv[2];
const L = (n) => JSON.parse(fs.readFileSync(path.join(D, n + '.json'), 'utf8')).rows;
const t0 = Date.now();
const data = E.prepare({ 매출: L('sales'), 반품: L('returns'), 취소: L('cancels'), 입고: L('stock_hist'), 협찬: L('sponsor_hist'), 월목표: L('targets_hist'), 상품: L('products') });
const { glossary, requests } = JSON.parse(fs.readFileSync(path.join(__dirname, 'recipes.json'), 'utf8'));
const fix = (v) => (typeof v === 'number' && !Number.isFinite(v) ? (Number.isNaN(v) ? null : v > 0 ? 'inf' : '-inf') : v);
const run = (r) => { try { return E.run(r, data, glossary).map((row) => Object.fromEntries(Object.entries(row).map(([c, v]) => [c, fix(v)]))); } catch (e) { return { 오류: e.message }; } };
const out = {}; for (const q of requests) out[q.id] = run(q.recipe);
const t1 = Date.now();
fs.writeFileSync(path.join(__dirname, 'js_results.json'), JSON.stringify(out));
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, 'edge.json'), 'utf8')); const e = {};
for (const g of ['ok', 'bad']) for (const [k, r] of Object.entries(spec[g])) e[k] = run(r);
fs.writeFileSync(path.join(__dirname, 'js_edge.json'), JSON.stringify(e));
console.log(`JS: 레시피 ${requests.length}개 ${t1 - t0}ms (준비 포함)`);
