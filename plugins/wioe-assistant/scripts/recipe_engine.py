"""레시피 엔진 (파이썬). 대시보드 화면의 recipe.js와 같은 규칙으로 계산한다 — 미리보기·검산용.

레시피는 JSON 데이터다. 항목:
  데이터      매출·반품·취소·입고·협찬·월목표·상품. 상품 정보(시즌·판매가·원가)는 상품명으로 자동 연결
  자동 기준   스타일·색상·사이즈(상품명 분리), 일자·주(일요일 시작일)·년월·요일
  행계산      묶기 전에 행마다 계산하는 새 열 (예: 원가금액 = 원가 * 수량)
  걸러내기    열 = 값/목록, 이상/이하/미만/초과, 포함(글자)
  기간        전체·최근(일)·이번달·지난달·지난달같은기간·달·범위·이번주·기준월까지. 기준일 = 매출 마지막 기록일(기준 월을 주면 그 달의 마지막 기록일)
  묶기        최대 2개
  계산        합계·평균·최대·최소·개수·고유개수·마지막
  나란히      여러 하위 레시피를 같은 기준으로 붙임 (없으면 0)
  결과계산    계산 결과끼리 사칙연산 + 최대/최소/반올림, 변수(남은일수·이번달일수·경과일수)
  구성비·누적·전기대비·이동평균
  결과거르기  계산 뒤에 거르기 · 다시묶기  결과를 한 번 더 묶기
  정렬·상위·기타묶기
  용어        용어집(glossary.json)의 레시피를 이름으로 불러옴

두 엔진이 지키는 규칙: 묶기·나란히 결과는 기준 값 순서(빈 값은 맨 뒤, 버리지 않음), 안정 정렬,
빈 하위 결과도 열은 남기고 0, 결과계산에서 0으로 나누면 값 없음.
"""
import ast
import calendar
import json
import operator
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
DATASET = {'매출': 'sales', '반품': 'returns', '취소': 'cancels', '입고': 'stock_hist', '협찬': 'sponsor_hist', '월목표': 'targets_hist', '상품': 'products'}


def load_glossary(extra=None):
    """플러그인 용어집 + 구성표에 추가한 용어. 이름 → 레시피."""
    g = {k: v['레시피'] for k, v in json.loads((HERE / 'glossary.json').read_text(encoding='utf-8'))['용어'].items()}
    for k, v in (extra or {}).items():
        g[k] = v['레시피']
    return g


def load_formats(extra=None):
    """용어집의 열 형식(원·개·%·소수) + 구성표에 추가한 용어의 형식. 열 이름 → 형식."""
    f = {}
    for v in json.loads((HERE / 'glossary.json').read_text(encoding='utf-8'))['용어'].values():
        f.update(v.get('형식') or {})
    for v in (extra or {}).values():
        f.update(v.get('형식') or {})
    return f


class Data:
    """rows: 대시보드 데이터셋 이름(sales, returns …) → 행 목록. build_dashboard_data.build_rows가 만드는 것과 같음."""

    def __init__(self, rows, month=None):
        P = pd.DataFrame(rows['products'], columns=['상품명', '시즌', '판매가', '원가'])
        p = P[['상품명', '시즌', '판매가', '원가']].drop_duplicates('상품명')
        t = {}
        for key, name in DATASET.items():
            t[key] = P.copy() if key == '상품' else pd.DataFrame(rows[name])
        for k in ['입고', '협찬']:
            if '수량' in t[k].columns:
                t[k]['수량'] = pd.to_numeric(t[k]['수량'], errors='coerce').fillna(0)
        for k, df in t.items():
            if '상품명' in df.columns and k != '상품':
                cols = [c for c in ['시즌', '판매가', '원가'] if c not in df.columns]
                df = df.merge(p[['상품명'] + cols], on='상품명', how='left')
            if '상품명' in df.columns:
                parts = df['상품명'].astype(str).str.split('_')
                df['스타일'] = parts.map(lambda x: '_'.join(x[:-2]) if len(x) >= 3 else x[0])
                df['색상'] = parts.map(lambda x: x[-2] if len(x) >= 3 else (x[1] if len(x) == 2 else ''))
                df['사이즈'] = parts.map(lambda x: x[-1].upper() if len(x) >= 3 else '')
            if '일자' in df.columns:
                d = pd.to_datetime(df['일자'], errors='coerce', format='%Y-%m-%d')
                df['_d'] = d
                df['주'] = (d - pd.to_timedelta((d.dt.dayofweek + 1) % 7, unit='D')).dt.strftime('%Y-%m-%d')
                df['요일'] = d.dt.dayofweek.map(lambda i: '월화수목금토일'[int(i)] if pd.notna(i) else '')
                if '년월' not in df.columns:
                    df['년월'] = d.dt.strftime('%Y-%m')
            t[k] = df
        self.t = t
        sd = t['매출']['_d'] if '_d' in t['매출'].columns else pd.Series(dtype='datetime64[ns]')
        if month and (sd.dt.strftime('%Y-%m') == month).any():
            sd = sd[sd.dt.strftime('%Y-%m') == month]
        self.기준일 = sd.max() if len(sd.dropna()) else pd.Timestamp.today().normalize()
        y, m = self.기준일.year, self.기준일.month
        n = calendar.monthrange(y, m)[1]
        self.vars = {'이번달일수': n, '경과일수': self.기준일.day, '남은일수': n - self.기준일.day}


# ---------- 안전한 계산식 (사칙연산 + 함수 몇 개만) ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_FN = {'최대': lambda *a: _vmax(*a), '최소': lambda *a: _vmin(*a), '반올림': lambda x, n=0: x.round(n) if hasattr(x, 'round') else round(x, n)}


def _vmax(a, b):
    return a.clip(lower=b) if hasattr(a, 'clip') else max(a, b)


def _vmin(a, b):
    return a.clip(upper=b) if hasattr(a, 'clip') else min(a, b)


def calc(expr, env):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Div):
                if hasattr(b, 'replace'):
                    b = b.replace(0, float('nan'))
                elif b == 0:
                    return float('nan')
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in env:
                return env[n.id]
            raise ValueError(f'계산식에 모르는 이름: {n.id}')
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FN:
            return _FN[n.func.id](*[ev(a) for a in n.args])
        raise ValueError('계산식에 쓸 수 없는 표현')
    return ev(ast.parse(expr, mode='eval'))


# ---------- 기간 ----------
def period_mask(df, per, data):
    if not per or per.get('종류') == '전체':
        return pd.Series(True, index=df.index)
    d = df['_d'] if '_d' in df.columns else None
    ref = data.기준일
    k = per['종류']
    if d is None and k in ('최근', '범위', '이번주'):
        raise ValueError(f"이 데이터에는 일자가 없어 기간 '{k}'을 쓸 수 없어요")
    if k == '기준월까지':  # V2: 수수료율처럼 '그 달 값이 없으면 가장 최근 달 값'에 씀
        return df['년월'] <= ref.strftime('%Y-%m')
    if k in ('이번달', '지난달', '지난달같은기간', '달') and d is None:  # 월목표처럼 년월만 있는 데이터
        ym = {'이번달': ref.strftime('%Y-%m'), '달': per.get('값')}.get(k)
        if k in ('지난달', '지난달같은기간'):
            ym = (ref - pd.DateOffset(months=1)).strftime('%Y-%m')
        return df['년월'] == ym
    if k == '최근':
        return (d > ref - pd.Timedelta(days=per['일'])) & (d <= ref)
    if k == '이번달':
        return (d.dt.year == ref.year) & (d.dt.month == ref.month)
    if k == '지난달':
        p = ref - pd.DateOffset(months=1)
        return (d.dt.year == p.year) & (d.dt.month == p.month)
    if k == '지난달같은기간':
        p = ref - pd.DateOffset(months=1)
        return (d.dt.year == p.year) & (d.dt.month == p.month) & (d.dt.day <= ref.day)
    if k == '달':
        return df['년월'] == per['값']
    if k == '범위':
        return (d >= pd.Timestamp(per['시작'])) & (d <= pd.Timestamp(per['끝']))
    if k == '이번주':
        start = ref - pd.Timedelta(days=(ref.dayofweek + 1) % 7)
        return (d >= start) & (d <= ref)
    raise ValueError(f'모르는 기간: {k}')


def apply_filters(df, fs):
    for f in fs or []:
        c = df[f['열']]
        if '값' in f:
            v = f['값'] if isinstance(f['값'], list) else [f['값']]
            df = df[c.isin(v)]
        for key, op in (('이상', operator.ge), ('이하', operator.le), ('초과', operator.gt), ('미만', operator.lt)):
            if key in f:
                df = df[op(df[f['열']], f[key])]
        if '포함' in f:
            df = df[df[f['열']].astype(str).str.contains(f['포함'], case=False, na=False)]
    return df


_AGG = {'합계': 'sum', '평균': 'mean', '최대': 'max', '최소': 'min', '개수': 'size', '고유개수': 'nunique', '마지막': 'last'}


LIST_KEYS = ('걸러내기', '결과거르기')
DICT_KEYS = ('계산', '행계산', '결과계산')


def merge_term(base, over):
    """용어 레시피 위에 덧붙인 항목을 얹는다. 걸러내기·결과거르기는 이어 붙이고(용어의 조건 유지), 계산·행계산·결과계산은 합치고, 나머지는 바꾼다."""
    for k, v in over.items():
        if k in LIST_KEYS and isinstance(base.get(k), list) and isinstance(v, list):
            base[k] = base[k] + v
        elif k in DICT_KEYS and isinstance(base.get(k), dict) and isinstance(v, dict):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return base


def run(r, data, glossary=None):
    glossary = glossary or {}
    if '용어' in r:  # 용어집 레시피를 불러와 덮어쓰기 항목만 바꿈
        if r['용어'] not in glossary:
            raise ValueError(f"용어집에 없는 용어: {r['용어']}")
        base = merge_term(json.loads(json.dumps(glossary[r['용어']])), {k: v for k, v in r.items() if k != '용어'})
        return run(base, data, glossary)
    keys = r.get('묶기', [])
    if len(keys) > 2:
        raise ValueError('묶기는 두 개까지')
    if '나란히' in r:
        out = None
        for name, sub in r['나란히'].items():
            sub = json.loads(json.dumps(sub))
            sub['_하위'] = True
            if not sub.get('묶기고정'):
                sub['묶기'] = keys
            if not sub.get('기간고정') and r.get('기간'):
                sub['기간'] = r['기간']
            if r.get('걸러내기'):  # 위 레시피의 걸러내기는 그 열이 있는 하위 데이터에만 적용
                cols = data.t[sub['데이터']].columns if '데이터' in sub else []
                sub['걸러내기'] = (sub.get('걸러내기') or []) + [f for f in r['걸러내기'] if f['열'] in cols]
            if sub.get('다시묶기', {}).get('묶기') == '바깥':
                sub['다시묶기'] = {**sub['다시묶기'], '묶기': keys}
            res = run(sub, data, glossary)
            res = res.rename(columns={c: f'{name}{c}' if c not in keys else c for c in res.columns})
            if not keys:
                out = res if out is None else pd.concat([out, res], axis=1)
            else:
                out = res if out is None else out.merge(res, on=keys, how='outer')
        df = out.fillna(0)
        r = {k: v for k, v in r.items() if k != '걸러내기'}  # 이미 하위에 적용함
    else:
        if r.get('데이터') not in data.t:
            raise ValueError(f"모르는 데이터: {r.get('데이터')}")
        df = data.t[r['데이터']].copy()
        for name, ex in (r.get('행계산') or {}).items():
            env = {c: df[c] for c in df.columns}
            df[name] = calc(ex, env)
        for c in [f['열'] for f in r.get('걸러내기') or []] + list(keys):
            if c not in df.columns:
                raise ValueError(f'모르는 열: {c}')
        df = df[period_mask(df, r.get('기간'), data)]
        df = apply_filters(df, r.get('걸러내기'))
        if '_d' in df.columns:
            df = df.sort_values('_d', kind='stable')
        elif '년월' in df.columns:
            df = df.sort_values('년월', kind='stable')
        aggs = r.get('계산', {})
        if keys:
            g = df.groupby(keys, dropna=False)
            parts = []
            for out_name, (col, how) in aggs.items():
                s = g.size() if how == '개수' else g[col].agg(_AGG[how])
                parts.append(s.rename(out_name))
            df = pd.concat(parts, axis=1).reset_index()
        else:
            row = {}
            for out_name, (col, how) in aggs.items():
                row[out_name] = len(df) if how == '개수' else (df[col].agg(_AGG[how]) if len(df) else 0)
            df = pd.DataFrame([row])
    for name, ex in (r.get('결과계산') or {}).items():
        env = {**data.vars, **{c: df[c] for c in df.columns}}
        df[name] = calc(ex, env)
    if '상품명' in keys and not r.get('_하위'):  # 상품별 결과에는 상품 정보(시즌·판매가·원가·스타일·색상·사이즈)를 다시 붙임
        info = data.t['상품'][['상품명', '시즌', '판매가', '원가', '스타일', '색상', '사이즈']]
        add = [c for c in info.columns if c not in df.columns]
        if len(add):
            df = df.merge(info[['상품명'] + add].drop_duplicates('상품명'), on='상품명', how='left')
    tkey = next((k for k in keys if k in ('일자', '주', '년월')), None)
    other = [k for k in keys if k != tkey] if tkey else []  # 시간 기준이 있을 때만 묶음별로 누적·전기대비
    if tkey:
        df = df.sort_values(other + [tkey], kind='stable')
    elif r.get('정렬'):
        df = df.sort_values(r['정렬']['열'], ascending=not r['정렬'].get('내림', True), kind='stable')
    for col in r.get('구성비', []):
        tot = df.groupby(tkey, dropna=False)[col].transform('sum') if tkey else df[col].sum()
        df[f'{col}구성비'] = df[col] / tot * 100
    for col in r.get('누적', []):
        df[f'{col}누적'] = df.groupby(other, dropna=False)[col].cumsum() if other else df[col].cumsum()
    if r.get('전기대비'):
        col = r['전기대비']
        prev = df.groupby(other, dropna=False)[col].shift(1) if other else df[col].shift(1)
        df[f'{col}전기대비'] = (df[col] / prev.replace(0, float('nan')) - 1) * 100
    if r.get('이동평균'):
        col, w = r['이동평균']['열'], r['이동평균']['창']
        f = (lambda s: s.rolling(w, min_periods=1).mean())
        df[f'{col}이동평균'] = df.groupby(other, dropna=False)[col].transform(f) if other else f(df[col])
    df = apply_filters(df, r.get('결과거르기'))
    if r.get('다시묶기'):
        rg = r['다시묶기']
        k2 = rg.get('묶기', [])
        if k2:
            g = df.groupby(k2, dropna=False)
            df = pd.concat([(g.size() if h == '개수' else g[c].agg(_AGG[h])).rename(n) for n, (c, h) in rg['계산'].items()], axis=1).reset_index()
        else:
            df = pd.DataFrame([{n: (len(df) if h == '개수' else df[c].agg(_AGG[h])) for n, (c, h) in rg['계산'].items()}])
    if r.get('정렬'):
        df = df.sort_values(r['정렬']['열'], ascending=not r['정렬'].get('내림', True), kind='stable')
    if r.get('상위'):
        n = r['상위']
        if tkey:  # 추이에서는 '전체 기간 합계 상위 N개 대상'만 남김
            col = r.get('상위기준') or next(iter(r.get('계산', {})), None)
            top = df.groupby(other, dropna=False)[col].sum().nlargest(n).index
            df = df[df.set_index(other).index.isin(top)]
        else:
            rest = df.iloc[n:]
            df = df.iloc[:n]
            if r.get('기타묶기') and len(rest):
                row = {c: rest[c].sum() for c in df.columns if c not in keys and pd.api.types.is_numeric_dtype(df[c])}
                row.update({k: '기타' for k in keys})
                df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    return df.reset_index(drop=True)
