"""대시보드 구성표 관리. 원장은 읽기만 한다.

구성표(원장 옆 대시보드_구성.json)는 기본 화면 위에 무엇을 더하고 무엇을 숨길지 적은 목록이다.
추가 위젯은 코드가 아니라 레시피(JSON)이고, 화면(recipe.js)과 이 프로그램(recipe_engine.py)이 같은 규칙으로 계산한다.
미리보기의 숫자는 이 프로그램이 원장에서 직접 계산한 값이다 = 대시보드에 나올 값.

사용:
  python dashboard_layout.py --ledger <원장.xlsx> show                         지금 구성 보기
  python dashboard_layout.py --ledger <원장.xlsx> catalog                      용어집·차트·기본 카드·데이터 열 보기
  python dashboard_layout.py --ledger <원장.xlsx> try --recipe r.json [--chart 표] [--show s.json]
                                                                              레시피 하나 계산해 보기 (구성표는 안 바뀜)
  python dashboard_layout.py --ledger <원장.xlsx> plan --ops ops.json --out plan.json
                                                                              바꿀 내용 검사·미리보기 (구성표는 안 바뀜)
  python dashboard_layout.py --ledger <원장.xlsx> apply --plan plan.json      반영 (반영 전 자동 백업)
  python dashboard_layout.py --ledger <원장.xlsx> check                        모든 추가 위젯이 지금 데이터로 계산되는지 점검
  python dashboard_layout.py --ledger <원장.xlsx> backups                      백업 목록
  python dashboard_layout.py --ledger <원장.xlsx> restore --name <백업 파일>   백업으로 되돌리기 (지금 구성도 먼저 백업)
  python dashboard_layout.py --ledger <원장.xlsx> export --out <폴더>          layout.json·glossary.json만 만들기 (구성만 바뀌었을 때)

종료 코드: 0 정상, 2 요청에 문제가 있음(메시지 확인), 3 미리보기 뒤 구성표가 바뀜(미리보기부터 다시)

ops.json은 작업 목록이다:
  {"작업": "위젯 추가", "위젯": {"이름", "설명", "레시피", "차트", "표시"}, "탭": "<탭 id>", "위치": "위|아래", "앞": "<위젯 id>"}
  {"작업": "위젯 바꾸기", "id": "w1", "값": {바꿀 항목만}}
  {"작업": "위젯 삭제", "id": "w1"}
  {"작업": "위젯 옮기기", "id": "w1", "탭": "...", "위치": "위|아래", "앞": "<위젯 id>"}
  {"작업": "숨기기", "id": "..."} / {"작업": "보이기", "id": "..."}   추가 위젯·기본 카드·탭(홈 제외) 모두
  {"작업": "탭 추가", "이름": "예측", "앞": "<추가 탭 id>"}            새 탭 id는 t1, t2 …. 같은 ops 안에서는 "새탭1", "새탭2"로 가리킴
  {"작업": "탭 이름", "id": "t1", "이름": "..."} / {"작업": "탭 삭제", "id": "t1"} / {"작업": "탭 옮기기", "id": "t1", "앞": "t2"}
  {"작업": "용어 추가", "이름": "...", "설명": "...", "레시피": {...}, "형식": {"열": "원|개|%|소수"}} / {"작업": "용어 바꾸기", ...} / {"작업": "용어 삭제", "이름": "..."}
  {"작업": "예외 요청", "요청": "<한 줄>", "내용": "<무엇을, 왜>"} / {"작업": "예외 요청 상태", "id": "r1", "상태": "대기|검토중|완료|보류"}
  {"작업": "기본으로"}                                                 추가 위젯·추가 탭·숨김을 모두 지움 (용어·예외 요청은 남김)
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import recipe_engine as E  # noqa: E402

HERE = Path(__file__).parent
BUILTIN_TABS = {'home': '홈', 'trend': '매출 추이', 'channels': '채널·정산', 'products': '상품·재고', 'checks': '데이터 점검'}
BUILTIN_CARDS = {
    'home-alert': ('home', '확인 필요 알림'), 'home-kpis': ('home', '핵심 숫자 카드 묶음'),
    'kpi-amt': ('home', '월 누적 주문금액 카드'), 'kpi-rate': ('home', '목표 달성률 카드'), 'kpi-pace': ('home', '목표까지 남은 하루 평균 카드'),
    'kpi-net': ('home', '순매출 카드'), 'kpi-day': ('home', '최근 기록일 주문금액 카드'),
    'home-daily': ('home', '일별 주문금액 차트'), 'home-ach': ('home', '판매처별 목표 달성률'),
    'trend-chart-card': ('trend', '기간별 주문금액 차트'), 'trend-table-card': ('trend', '기간별 표'),
    'ch-table-card': ('channels', '판매처별 실적과 예상 정산 표'), 'targets-card': ('channels', '월 목표 표'), 'gm-card': ('channels', '최근 12개월 판매처별 주문금액 표'),
    'inv-kpis': ('products', '재고 숫자 카드 묶음'), 'inv-card': ('products', '상품별 재고 표'), 'top-card': ('products', '월 상품 순위 표'),
    'basis-card': ('checks', '매출 금액 기준 안내'), 'chk-card': ('checks', '확인 필요 항목 표'), 'exc-card': ('checks', '예외 요청 목록'), 'imp-card': ('checks', '업로드 기록 표'),
}
CHARTS = {
    '숫자': '첫 줄의 값 하나를 큰 숫자로 (표시.값, 표시.보조로 아래 작은 글씨)',
    '꺾은선': '시간(일자·주·년월)에 따른 값. 묶기 둘이면 다른 하나가 선 여러 개',
    '막대': '첫 기준별 값 (세로)',
    '가로 막대': '첫 기준별 값 (가로, 이름이 길 때)',
    '누적 막대': '첫 기준별로 둘째 기준을 쌓음 (묶기 2개)',
    '묶은 막대': '첫 기준별로 값 여러 개(표시.값들) 또는 둘째 기준을 나란히',
    '막대 + 선': '첫 기준별 막대(표시.값) + 오른쪽 축의 선(표시.선)',
    '표': '결과 그대로 (표시.열로 열 고르기)',
    '표 펼침': '첫 기준이 줄, 둘째 기준이 열, 칸은 표시.값',
    '진행 막대': '첫 기준별 % 막대 (표시.값, 100%에서 꽉 참)',
    '달력': '일자별 값을 달력 칸에 (묶기에 일자)',
}
RECIPE_KEYS = {'데이터', '행계산', '걸러내기', '기간', '묶기', '계산', '나란히', '결과계산', '구성비', '누적', '전기대비', '이동평균',
               '결과거르기', '다시묶기', '정렬', '상위', '상위기준', '기타묶기', '용어', '기간고정', '묶기고정'}
SHOW_KEYS = {'값', '값들', '선', '보조', '열', '형식', '단위'}
TIME_KEYS = ('일자', '주', '년월')
MAX_ROWS = 2000


# ---------- 숫자 형식 (widgets.js와 같은 규칙) ----------
def col_format(col, show=None, gfmt=None):
    """열 형식: 위젯의 표시.형식 → 용어집의 형식 → 열 이름 규칙 (widgets.js와 같음)."""
    f = ((show or {}).get('형식') or {}).get(col) or (gfmt or {}).get(col)
    if f:
        return f
    c = str(col)
    if '수수료율' in c:
        return '소수'
    if any(k in c for k in ('률', '율', '구성비', '대비', '비중', '%')):
        return '%'
    if any(k in c for k in ('금액', '매출', '정산', '목표', '원가', '판매가', '객단가', '마진', '하루평균')):
        return '원'
    if any(k in c for k in ('수량', '개수', '재고', '건수', '상품수', '주문수', '부족')) or c.endswith('수'):
        return '개'
    return '소수'


DEC = {'원': 0, '개': 0, '%': 1, '소수': 2}


def rnd(v, fmt):
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return v
    d = DEC.get(fmt, 2)
    r = math.floor(v * 10 ** d + 0.5) / 10 ** d
    return int(r) if d == 0 else r


def clean(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(v, 'item'):
        v = v.item()
    if isinstance(v, float) and math.isinf(v):
        return None
    return v


def result_rows(df, show=None, gfmt=None):
    """엔진 결과 → 화면에 나올 값(형식대로 반올림)."""
    cols = [c for c in df.columns if not str(c).startswith('_')]
    rows = []
    for rec in df[cols].to_dict('records'):
        rows.append({c: rnd(clean(v), col_format(c, show, gfmt)) for c, v in rec.items()})
    return cols, rows


# ---------- 파일 ----------
def paths(ledger):
    d = Path(ledger).parent
    return d / '대시보드_구성.json', d / '대시보드_구성_백업'


def empty():
    return {'버전': 1, '탭': [], '위젯': [], '기본숨김': [], '용어': {}, '예외요청': []}


def load(ledger):
    f, _ = paths(ledger)
    if not f.exists():
        return empty(), ''
    raw = f.read_bytes()
    lay = json.loads(raw.decode('utf-8'))
    for k, v in empty().items():
        lay.setdefault(k, v)
    return lay, hashlib.sha256(raw).hexdigest()


def backup(ledger):
    f, bdir = paths(ledger)
    if not f.exists():
        return None
    bdir.mkdir(exist_ok=True)
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d_%H%M%S')
    name, n = f'대시보드_구성_{stamp}.json', 2
    while (bdir / name).exists():  # 같은 초에 두 번 백업해도 덮어쓰지 않게 (되돌리기 대상 보호)
        name, n = f'대시보드_구성_{stamp}_{n}.json', n + 1
    shutil.copy2(f, bdir / name)
    return name


def save(ledger, lay):
    f, _ = paths(ledger)
    f.write_text(json.dumps(lay, ensure_ascii=False, indent=1), encoding='utf-8')


_DATA = {}


def data(ledger, month=None):
    key = (str(ledger), month)
    if key not in _DATA:
        from build_dashboard_data import build_rows
        built, _ = build_rows(ledger)
        _DATA[key] = E.Data({k: v[0] for k, v in built.items()}, month=month)
    return _DATA[key]


# ---------- 검사 ----------
class Bad(Exception):
    pass


def check_recipe_shape(r, where='레시피'):
    if not isinstance(r, dict):
        raise Bad(f'{where}는 {{…}} 모양이어야 해요.')
    extra = set(r) - RECIPE_KEYS - {'_하위'}
    if extra:
        raise Bad(f'{where}에 모르는 항목: {", ".join(sorted(extra))}')
    if '데이터' not in r and '나란히' not in r and '용어' not in r:
        raise Bad(f'{where}에 데이터·나란히·용어 중 하나가 있어야 해요.')
    if len(r.get('묶기') or []) > 2:
        raise Bad('묶기는 두 개까지예요.')
    for n, spec in (r.get('계산') or {}).items():
        if not (isinstance(spec, list) and len(spec) == 2 and spec[1] in E._AGG):
            raise Bad(f'계산 "{n}"은 ["열", "합계|평균|최대|최소|개수|고유개수|마지막"] 모양이어야 해요.')
    for name, sub in (r.get('나란히') or {}).items():
        check_recipe_shape(sub, f'나란히 "{name}"')


def evaluate(ledger, w, glossary, gfmt=None):
    """위젯 하나를 계산해 (열, 화면 값 행) 반환. 문제가 있으면 Bad."""
    for k in ('이름', '레시피', '차트'):
        if not w.get(k):
            raise Bad(f'위젯에 "{k}"이 없어요.')
    if w['차트'] not in CHARTS:
        raise Bad(f'모르는 차트 "{w["차트"]}". 쓸 수 있는 차트: {", ".join(CHARTS)}')
    show = w.get('표시') or {}
    if set(show) - SHOW_KEYS:
        raise Bad(f'표시에 모르는 항목: {", ".join(sorted(set(show) - SHOW_KEYS))}')
    check_recipe_shape(w['레시피'])
    try:
        df = E.run(copy.deepcopy(w['레시피']), data(ledger), glossary)
    except Bad:
        raise
    except Exception as e:  # noqa: BLE001  (엔진의 거절 메시지를 그대로 전함)
        raise Bad(f'계산할 수 없어요: {e}')
    cols, rows = result_rows(df, show, gfmt)
    keys = list(expand(w['레시피'], glossary).get('묶기') or [])
    rkeys = (expand(w['레시피'], glossary).get('다시묶기') or {}).get('묶기')
    if rkeys:
        keys = list(rkeys)
    nums = [c for c in cols if c not in keys and any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)]
    need = [show[k] for k in ('값', '선') if show.get(k)] + list(show.get('값들') or []) + list(show.get('열') or []) + [b.get('열') for b in show.get('보조') or [] if isinstance(b, dict)]
    for c in need:
        if c not in cols:
            raise Bad(f'표시에 쓴 열 "{c}"이 결과에 없어요. 결과 열: {", ".join(cols)}')
    ch = w['차트']
    if ch == '꺾은선' and not any(k in TIME_KEYS for k in keys):
        raise Bad('꺾은선은 묶기에 일자·주·년월 중 하나가 있어야 해요.')
    if ch in ('누적 막대', '표 펼침') and len(keys) != 2:
        raise Bad(f'{ch}은 묶기가 두 개여야 해요.')
    if ch == '달력' and '일자' not in keys:
        raise Bad('달력은 묶기에 일자가 있어야 해요.')
    if ch in ('막대', '가로 막대', '진행 막대', '묶은 막대', '막대 + 선') and not keys:
        raise Bad(f'{ch}은 묶기가 있어야 해요 (무엇별로 볼지).')
    if ch == '막대 + 선' and not show.get('선'):
        raise Bad('막대 + 선은 표시.선(선으로 그릴 열)이 있어야 해요.')
    if ch not in ('표', '숫자') and not (show.get('값') or show.get('값들') or nums):
        raise Bad('그릴 숫자 열이 없어요.')
    if len(rows) > MAX_ROWS and ch != '표':
        raise Bad(f'결과가 {len(rows)}줄이라 차트로 그리기엔 너무 많아요. 상위 N개나 기간으로 줄여주세요.')
    return cols, rows, keys


def expand(r, glossary):
    if isinstance(r, dict) and '용어' in r and r['용어'] in glossary:
        b = E.merge_term(copy.deepcopy(glossary[r['용어']]), {k: v for k, v in r.items() if k != '용어'})
        return expand(b, glossary)
    return r


# ---------- 설명 문장 ----------
def describe(r, glossary):
    parts = []
    if '용어' in r:
        parts.append(f'용어 "{r["용어"]}"')
    if r.get('데이터'):
        parts.append(f'{r["데이터"]}에서')
    if r.get('나란히'):
        parts.append('(' + ' / '.join(f'{k}: {describe(v, glossary)}' for k, v in r['나란히'].items()) + ')')
    per = r.get('기간') or {}
    k = per.get('종류')
    if k == '최근':
        parts.append(f'최근 {per["일"]}일')
    elif k == '달':
        parts.append(per.get('값', ''))
    elif k == '범위':
        parts.append(f'{per.get("시작")}~{per.get("끝")}')
    elif k and k != '전체':
        parts.append({'이번달': '이번 달', '지난달': '지난달', '지난달같은기간': '지난달 같은 기간', '이번주': '이번 주', '기준월까지': '기준 월까지'}.get(k, k))
    for f in r.get('걸러내기') or []:
        cond = ', '.join(f'{op} {f[op]}' for op in ('이상', '이하', '초과', '미만') if op in f)
        if '값' in f:
            v = f['값'] if isinstance(f['값'], list) else [f['값']]
            cond = '·'.join(map(str, v))
        if '포함' in f:
            cond = f'"{f["포함"]}" 포함'
        parts.append(f'{f["열"]} {cond}만')
    for n, ex in (r.get('행계산') or {}).items():
        parts.append(f'줄마다 {n} = {ex}')
    if r.get('묶기'):
        parts.append('·'.join(r['묶기']) + '별로 묶어')
    for n, (c, h) in (r.get('계산') or {}).items():
        parts.append(f'{c} {h}' + (f'(→{n})' if n != c else ''))
    for n, ex in (r.get('결과계산') or {}).items():
        parts.append(f'{n} = {ex}')
    for key, word in (('구성비', '구성비'), ('누적', '누적')):
        if r.get(key):
            parts.append(f'{"·".join(r[key])} {word}')
    if r.get('전기대비'):
        parts.append(f'{r["전기대비"]} 전기 대비')
    if r.get('이동평균'):
        parts.append(f'{r["이동평균"]["열"]} {r["이동평균"]["창"]}개 이동평균')
    for f in r.get('결과거르기') or []:
        parts.append(f'결과에서 {f["열"]} ' + ', '.join(f'{op} {f[op]}' for op in ('이상', '이하', '초과', '미만', '값', '포함') if op in f))
    if r.get('다시묶기'):
        rg = r['다시묶기']
        parts.append(('·'.join(rg['묶기']) + '별로 ' if rg.get('묶기') else '전체로 ') + ', '.join(f'{c} {h}' for c, h in rg['계산'].values()))
    if r.get('정렬'):
        parts.append(f'{r["정렬"]["열"]} {"작은" if r["정렬"].get("내림") is False else "큰"} 순')
    if r.get('상위'):
        parts.append(f'상위 {r["상위"]}개')
    return ' · '.join(p for p in parts if p)


def fmt_val(v, fmt):
    if v is None:
        return '—'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        d = DEC.get(fmt, 2)
        s = f'{v:,.{d}f}'
        return s
    return str(v)


def table_text(cols, rows, show, n=8, gfmt=None, total=None):
    cols = list((show or {}).get('열') or cols)  # 화면의 표와 같은 열
    if not rows:
        return '  (결과 없음 — 화면에는 "이 조건에 해당하는 기록이 없어요"로 보여요)'
    head = [str(c) for c in cols]
    body = [[fmt_val(r.get(c), col_format(c, show, gfmt)) for c in cols] for r in rows[:n]]
    w = [max(len(h), *(len(b[i]) for b in body)) for i, h in enumerate(head)]
    lines = ['  ' + ' | '.join(h.ljust(w[i]) for i, h in enumerate(head))]
    lines += ['  ' + ' | '.join(b[i].rjust(w[i]) for i in range(len(head))) for b in body]
    total = total if total is not None else len(rows)
    if total > n:
        lines.append(f'  … 모두 {total}줄')
    return '\n'.join(lines)


# ---------- 작업 적용 ----------
def tab_names(lay):
    names = dict(BUILTIN_TABS)
    names.update({t['id']: t['이름'] for t in lay['탭']})
    return names


def next_id(prefix, used):
    n = 1
    while f'{prefix}{n}' in used:
        n += 1
    return f'{prefix}{n}'


def apply_ops(lay, ops, ledger):
    lay = copy.deepcopy(lay)
    notes, touched = [], []
    newtabs = {}
    glossary = E.load_glossary(lay['용어'])

    def tab_ref(t):
        t = newtabs.get(t, t)
        if t not in tab_names(lay):
            raise Bad(f'없는 탭 "{t}". 탭: ' + ', '.join(f'{k}({v})' for k, v in tab_names(lay).items()))
        return t

    def widget(i):
        for w in lay['위젯']:
            if w['id'] == i:
                return w
        raise Bad(f'없는 위젯 "{i}".')

    def place(w, tab, pos, before):
        lay['위젯'] = [x for x in lay['위젯'] if x['id'] != w['id']]
        w['탭'], w['위치'] = tab, pos
        idx = len(lay['위젯'])
        if before:
            idx = next((j for j, x in enumerate(lay['위젯']) if x['id'] == before), None)
            if idx is None:
                raise Bad(f'"앞"에 쓴 위젯 "{before}"이 없어요.')
        lay['위젯'].insert(idx, w)

    for op in ops:
        kind = op.get('작업')
        if kind == '위젯 추가':
            w = dict(op.get('위젯') or {})
            w['id'] = next_id('w', {x['id'] for x in lay['위젯']})
            pos = op.get('위치', '아래')
            if pos not in ('위', '아래'):
                raise Bad('위치는 "위" 또는 "아래"예요.')
            place(w, tab_ref(op.get('탭') or 'home'), pos, op.get('앞'))
            touched.append(w['id'])
            notes.append(f'추가: {w["id"]} "{w.get("이름")}" → {tab_names(lay)[w["탭"]]} 탭 {pos}쪽')
        elif kind == '위젯 바꾸기':
            w = widget(op.get('id'))
            vals = op.get('값') or {}
            bad = set(vals) - {'이름', '설명', '레시피', '차트', '표시'}
            if bad:
                raise Bad(f'바꿀 수 없는 항목: {", ".join(sorted(bad))} (탭·위치는 "위젯 옮기기")')
            w.update(vals)
            touched.append(w['id'])
            notes.append(f'바꾸기: {w["id"]} "{w["이름"]}" ({", ".join(vals)})')
        elif kind == '위젯 삭제':
            w = widget(op.get('id'))
            lay['위젯'] = [x for x in lay['위젯'] if x['id'] != w['id']]
            notes.append(f'삭제: {w["id"]} "{w["이름"]}"')
        elif kind == '위젯 옮기기':
            w = widget(op.get('id'))
            pos = op.get('위치', w['위치'])
            place(w, tab_ref(op.get('탭') or w['탭']), pos, op.get('앞'))
            notes.append(f'옮기기: {w["id"]} "{w["이름"]}" → {tab_names(lay)[w["탭"]]} 탭 {pos}쪽')
        elif kind in ('숨기기', '보이기'):
            i = newtabs.get(op.get('id'), op.get('id'))
            hide = kind == '숨기기'
            if i == 'home':
                raise Bad('홈 탭은 숨길 수 없어요.')
            if any(w['id'] == i for w in lay['위젯']):
                widget(i)['숨김'] = hide
                label = f'위젯 {i} "{widget(i)["이름"]}"'
            elif i in BUILTIN_CARDS or i in BUILTIN_TABS or any(t['id'] == i for t in lay['탭']):
                s = set(lay['기본숨김'])
                (s.add if hide else s.discard)(i)
                lay['기본숨김'] = sorted(s)
                label = (f'기본 카드 "{BUILTIN_CARDS[i][1]}"' if i in BUILTIN_CARDS else f'탭 "{tab_names(lay)[i]}"')
            else:
                raise Bad(f'"{i}"을 찾을 수 없어요. 기본 카드 id는 catalog로 볼 수 있어요.')
            notes.append(f'{kind}: {label}')
        elif kind == '탭 추가':
            name = (op.get('이름') or '').strip()
            if not name:
                raise Bad('탭 이름이 없어요.')
            if name in tab_names(lay).values():
                raise Bad(f'"{name}" 탭이 이미 있어요.')
            tid = next_id('t', {t['id'] for t in lay['탭']})
            t = {'id': tid, '이름': name}
            idx = len(lay['탭'])
            if op.get('앞'):
                idx = next((j for j, x in enumerate(lay['탭']) if x['id'] == newtabs.get(op['앞'], op['앞'])), None)
                if idx is None:
                    raise Bad('"앞"에는 추가한 탭 id를 써요 (기본 탭 뒤에 붙어요).')
            lay['탭'].insert(idx, t)
            newtabs[f'새탭{len(newtabs) + 1}'] = tid
            notes.append(f'탭 추가: {tid} "{name}"')
        elif kind in ('탭 이름', '탭 삭제', '탭 옮기기'):
            i = newtabs.get(op.get('id'), op.get('id'))
            t = next((x for x in lay['탭'] if x['id'] == i), None)
            if not t:
                raise Bad(f'"{i}"은 추가한 탭이 아니에요. 기본 탭은 숨기기만 할 수 있어요.')
            if kind == '탭 이름':
                t['이름'] = op['이름']
                notes.append(f'탭 이름: {i} → "{op["이름"]}"')
            elif kind == '탭 삭제':
                gone = [w for w in lay['위젯'] if w['탭'] == i]
                lay['위젯'] = [w for w in lay['위젯'] if w['탭'] != i]
                lay['탭'] = [x for x in lay['탭'] if x['id'] != i]
                lay['기본숨김'] = [x for x in lay['기본숨김'] if x != i]
                notes.append(f'탭 삭제: {i} "{t["이름"]}" (안의 위젯 {len(gone)}개도 삭제)')
            else:
                lay['탭'] = [x for x in lay['탭'] if x['id'] != i]
                idx = len(lay['탭'])
                if op.get('앞'):
                    idx = next((j for j, x in enumerate(lay['탭']) if x['id'] == newtabs.get(op['앞'], op['앞'])), len(lay['탭']))
                lay['탭'].insert(idx, t)
                notes.append(f'탭 옮기기: {i} "{t["이름"]}"')
        elif kind in ('용어 추가', '용어 바꾸기'):
            name = (op.get('이름') or '').strip()
            builtin = json.loads((HERE / 'glossary.json').read_text(encoding='utf-8'))['용어']
            if name in builtin:
                raise Bad(f'"{name}"은 기본 용어라 바꿀 수 없어요. 다른 이름으로 추가해주세요.')
            if kind == '용어 추가' and name in lay['용어']:
                raise Bad(f'"{name}" 용어가 이미 있어요 (바꾸려면 "용어 바꾸기").')
            if kind == '용어 바꾸기' and name not in lay['용어']:
                raise Bad(f'추가한 용어 "{name}"이 없어요.')
            check_recipe_shape(op.get('레시피'))
            lay['용어'][name] = {'설명': op.get('설명', ''), '레시피': op['레시피'], '형식': op.get('형식') or {}}
            glossary = E.load_glossary(lay['용어'])
            try:
                E.run(copy.deepcopy(op['레시피']), data(ledger), glossary)
            except Exception as e:  # noqa: BLE001
                raise Bad(f'용어 "{name}"을 계산할 수 없어요: {e}')
            touched += [w['id'] for w in lay['위젯'] if json.dumps(w['레시피'], ensure_ascii=False).count(f'"용어": "{name}"')]
            notes.append(f'{kind}: "{name}" — {op.get("설명", "")}')
        elif kind == '용어 삭제':
            name = op.get('이름')
            if name not in lay['용어']:
                raise Bad(f'추가한 용어 "{name}"이 없어요.')
            users = [w['id'] for w in lay['위젯'] if f'"용어": "{name}"' in json.dumps(w['레시피'], ensure_ascii=False)]
            if users:
                raise Bad(f'용어 "{name}"을 쓰는 위젯이 있어요: {", ".join(users)}')
            del lay['용어'][name]
            notes.append(f'용어 삭제: "{name}"')
        elif kind == '예외 요청':
            rid = next_id('r', {x['id'] for x in lay['예외요청']})
            lay['예외요청'].append({'id': rid, '요청': op.get('요청', ''), '내용': op.get('내용', ''), '상태': '대기', '일시': dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')})
            notes.append(f'예외 요청 기록: {rid} "{op.get("요청", "")}"')
        elif kind == '예외 요청 상태':
            x = next((x for x in lay['예외요청'] if x['id'] == op.get('id')), None)
            if not x or op.get('상태') not in ('대기', '검토중', '완료', '보류'):
                raise Bad('없는 예외 요청이거나 상태가 대기·검토중·완료·보류가 아니에요.')
            x['상태'] = op['상태']
            notes.append(f'예외 요청 {x["id"]} 상태 → {op["상태"]}')
        elif kind == '기본으로':
            notes.append(f'기본으로: 추가 위젯 {len(lay["위젯"])}개·추가 탭 {len(lay["탭"])}개·숨김 {len(lay["기본숨김"])}개를 지움')
            lay['위젯'], lay['탭'], lay['기본숨김'] = [], [], []
        else:
            raise Bad(f'모르는 작업 "{kind}".')
        glossary = E.load_glossary(lay['용어'])
    # 바뀐 위젯은 모두 지금 데이터로 계산해 본다
    previews = {}
    for wid in dict.fromkeys(touched):
        w = next((x for x in lay['위젯'] if x['id'] == wid), None)
        if not w:
            continue
        try:
            cols, rows, _ = evaluate(ledger, w, glossary, E.load_formats(lay['용어']))
        except Bad as e:
            raise Bad(f'{wid} "{w.get("이름")}": {e}')
        previews[wid] = {'cols': cols, 'rows': rows[:50], 'n': len(rows)}
    return lay, notes, previews


# ---------- 내보내기 (대시보드 데이터셋) ----------
CODE = (HERE / 'dashboard_layout.py').read_text(encoding='utf-8')


def export(ledger, out):
    lay, _ = load(ledger)
    names = tab_names(lay)
    hidden = set(lay['기본숨김'])
    rows = []
    for i, t in enumerate(lay['탭']):
        rows.append({'종류': '탭', 'id': t['id'], '이름': t['이름'], '탭': '', '위치': '', '순서': i, '차트': '', '설명': '', '레시피': '', '표시': '', '상태': ''})
    order = {}
    for w in lay['위젯']:
        if w.get('숨김') or w['탭'] in hidden or w['탭'] not in names:
            continue
        k = (w['탭'], w['위치'])
        order[k] = order.get(k, -1) + 1
        rows.append({'종류': '위젯', 'id': w['id'], '이름': w['이름'], '탭': w['탭'], '위치': w['위치'], '순서': order[k], '차트': w['차트'],
                     '설명': w.get('설명', ''), '레시피': json.dumps(w['레시피'], ensure_ascii=False), '표시': json.dumps(w.get('표시') or {}, ensure_ascii=False), '상태': ''})
    for i in sorted(hidden):
        rows.append({'종류': '숨김', 'id': i, '이름': BUILTIN_CARDS.get(i, ('', BUILTIN_TABS.get(i, names.get(i, i))))[1], '탭': '', '위치': '', '순서': 0, '차트': '', '설명': '', '레시피': '', '표시': '', '상태': ''})
    for x in lay['예외요청']:
        rows.append({'종류': '예외요청', 'id': x['id'], '이름': x['요청'], '탭': '', '위치': '', '순서': 0, '차트': '', '설명': x['내용'], '레시피': '', '표시': '', '상태': f'{x["상태"]} · {x["일시"]}'})
    src = paths(ledger)[0].name
    meta = [{'label': '입력 파일', 'value': src}, {'label': '설명', 'value': '대시보드 구성표. 추가 위젯은 레시피(계산 방법)이고 화면이 원장 사본으로 계산함. 대화로 바꿈(대시보드 구성).'},
            {'label': 'dashboard_layout.py', 'value': CODE, 'type': 'code', 'lang': 'python'}]
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / 'layout.json').write_text(json.dumps({'rows': rows, 'meta': meta}, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    base = json.loads((HERE / 'glossary.json').read_text(encoding='utf-8'))
    grows = [{'용어': k, '설명': v['설명'], '출처': '기본', '레시피': json.dumps(v['레시피'], ensure_ascii=False), '형식': json.dumps(v.get('형식') or {}, ensure_ascii=False)} for k, v in base['용어'].items()]
    grows += [{'용어': k, '설명': v.get('설명', ''), '출처': '추가', '레시피': json.dumps(v['레시피'], ensure_ascii=False), '형식': json.dumps(v.get('형식') or {}, ensure_ascii=False)} for k, v in lay['용어'].items()]
    gmeta = [{'label': '입력 파일', 'value': f'glossary.json (플러그인) + {src}'}, {'label': '설명', 'value': base['설명']}]
    (Path(out) / 'glossary.json').write_text(json.dumps({'rows': grows, 'meta': gmeta}, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    return {'layout': len(rows), 'glossary': len(grows)}


# ---------- 명령 ----------
def show_layout(ledger):
    lay, _ = load(ledger)
    names = tab_names(lay)
    hidden = set(lay['기본숨김'])
    print('탭: ' + ', '.join(f'{k}({v}{", 숨김" if k in hidden else ""})' for k, v in names.items()))
    if not lay['위젯']:
        print('추가 위젯: 없음 (기본 화면 그대로)')
    for w in lay['위젯']:
        print(f'- {w["id"]} [{names.get(w["탭"], w["탭"])} {w["위치"]}] "{w["이름"]}" · {w["차트"]}{" · 숨김" if w.get("숨김") else ""}')
        print(f'    {describe(w["레시피"], E.load_glossary(lay["용어"]))}')
    if hidden & set(BUILTIN_CARDS):
        print('숨긴 기본 카드: ' + ', '.join(f'{i}({BUILTIN_CARDS[i][1]})' for i in sorted(hidden & set(BUILTIN_CARDS))))
    if lay['용어']:
        print('추가 용어: ' + ', '.join(lay['용어']))
    for x in lay['예외요청']:
        print(f'예외 요청 {x["id"]} [{x["상태"]}] {x["요청"]}')


def catalog():
    g = json.loads((HERE / 'glossary.json').read_text(encoding='utf-8'))['용어']
    print('[용어집]')
    for k, v in g.items():
        print(f'- {k}: {v["설명"]}')
    print('\n[차트]')
    for k, v in CHARTS.items():
        print(f'- {k}: {v}')
    print('\n[기본 탭] ' + ', '.join(f'{k}({v})' for k, v in BUILTIN_TABS.items()))
    print('[기본 카드 (숨기기 가능)]')
    for k, (t, n) in BUILTIN_CARDS.items():
        print(f'- {k} ({BUILTIN_TABS[t]}): {n}')
    print('\n[데이터와 열]')
    print('- 매출·반품·취소: 일자, 년월, 주차, 판매처, 목표그룹, 주문번호, 상품명, 수량, 금액')
    print('- 입고: 시즌, 상품명, 차수, 수량, 입고일 · 협찬: 시즌, 상품명, 수량, 일자, 메모 · 월목표: 년월, 목표그룹, 목표, 수수료율, 정산주기 · 상품: 상품명, 시즌, 판매가, 원가')
    print('- 자동으로 붙는 열: 상품 정보(시즌·판매가·원가), 스타일·색상·사이즈(상품명에서), 주(일요일 시작일)·요일')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ledger', required=True)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('show')
    sub.add_parser('catalog')
    p = sub.add_parser('try')
    p.add_argument('--recipe', required=True)
    p.add_argument('--chart', default='표')
    p.add_argument('--show')
    p = sub.add_parser('plan')
    p.add_argument('--ops', required=True)
    p.add_argument('--out', required=True)
    p = sub.add_parser('apply')
    p.add_argument('--plan', required=True)
    sub.add_parser('check')
    sub.add_parser('backups')
    p = sub.add_parser('restore')
    p.add_argument('--name', required=True)
    p = sub.add_parser('export')
    p.add_argument('--out', required=True)
    a = ap.parse_args()
    led = a.ledger
    if not Path(led).exists():
        print(f'원장을 찾을 수 없어요: {led}')
        return 2
    try:
        if a.cmd == 'show':
            show_layout(led)
        elif a.cmd == 'catalog':
            catalog()
        elif a.cmd == 'try':
            lay, _ = load(led)
            g = E.load_glossary(lay['용어'])
            w = {'이름': '시험', '레시피': json.loads(Path(a.recipe).read_text(encoding='utf-8')), '차트': a.chart,
                 '표시': json.loads(Path(a.show).read_text(encoding='utf-8')) if a.show else {}}
            gf = E.load_formats(lay['용어'])
            cols, rows, _ = evaluate(led, w, g, gf)
            d = data(led)
            print(f'계산: {describe(w["레시피"], g)}')
            print(f'기준일 {d.기준일.date()} · 결과 {len(rows)}줄')
            print(table_text(cols, rows, w['표시'], n=15, gfmt=gf))
        elif a.cmd == 'plan':
            lay, h = load(led)
            ops = json.loads(Path(a.ops).read_text(encoding='utf-8'))
            if isinstance(ops, dict):
                ops = [ops]
            new, notes, previews = apply_ops(lay, ops, led)
            Path(a.out).write_text(json.dumps({'base_hash': h, 'layout': new, 'notes': notes}, ensure_ascii=False, indent=1), encoding='utf-8')
            g = E.load_glossary(new['용어'])
            d = data(led)
            print('바뀌는 내용:')
            for n in notes:
                print(f'- {n}')
            for wid, pv in previews.items():
                w = next(x for x in new['위젯'] if x['id'] == wid)
                print(f'\n[{wid}] "{w["이름"]}" · {tab_names(new)[w["탭"]]} 탭 {w["위치"]}쪽 · {w["차트"]}')
                print(f'  계산: {describe(w["레시피"], g)}')
                print(f'  기준일 {d.기준일.date()} · 결과 {pv["n"]}줄 (대시보드에 나올 값)')
                print(table_text(pv['cols'], pv['rows'], w.get('표시'), gfmt=E.load_formats(new['용어']), total=pv['n']))
            print(f'\n미리보기를 {a.out}에 저장했어요. 확인받은 뒤 apply로 반영하세요.')
        elif a.cmd == 'apply':
            plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
            _, h = load(led)
            if h != plan['base_hash']:
                print('미리보기 뒤에 구성표가 바뀌었어요. 미리보기부터 다시 만들어주세요.')
                return 3
            b = backup(led)
            save(led, plan['layout'])
            print(json.dumps({'반영': plan['notes'], '백업': b}, ensure_ascii=False))
        elif a.cmd == 'check':
            lay, _ = load(led)
            g = E.load_glossary(lay['용어'])
            bad = 0
            for w in lay['위젯']:
                try:
                    _, rows, _ = evaluate(led, w, g, E.load_formats(lay['용어']))
                    print(f'정상 {w["id"]} "{w["이름"]}" ({len(rows)}줄)')
                except Bad as e:
                    bad += 1
                    print(f'문제 {w["id"]} "{w["이름"]}": {e}')
            print(f'추가 위젯 {len(lay["위젯"])}개 중 문제 {bad}개')
        elif a.cmd == 'backups':
            _, bdir = paths(led)
            files = sorted(bdir.glob('대시보드_구성_*.json'), reverse=True) if bdir.exists() else []
            if not files:
                print('백업이 없어요.')
            for f in files:
                lay = json.loads(f.read_text(encoding='utf-8'))
                print(f'{f.name} · 추가 위젯 {len(lay.get("위젯", []))}개 · 추가 탭 {len(lay.get("탭", []))}개 · 숨김 {len(lay.get("기본숨김", []))}개')
        elif a.cmd == 'restore':
            f, bdir = paths(led)
            src = bdir / a.name
            if not src.exists():
                print(f'백업 {a.name}을 찾을 수 없어요.')
                return 2
            json.loads(src.read_text(encoding='utf-8'))
            b = backup(led)
            shutil.copy2(src, f)
            print(json.dumps({'되돌림': a.name, '지금 구성 백업': b}, ensure_ascii=False))
        elif a.cmd == 'export':
            print(json.dumps(export(led, a.out), ensure_ascii=False))
    except Bad as e:
        print(f'요청에 문제가 있어요: {e}')
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
