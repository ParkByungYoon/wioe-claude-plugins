"""원장 → 대시보드용 데이터 파일(JSON). 원장을 바꾸지 않는다.

사용: python build_dashboard_data.py --ledger <원장.xlsx> --out <폴더>
만드는 파일: sales, returns, cancels, products, stock_hist, sponsor_hist, targets_hist, season_sheet, imports (.json)
각 파일은 {rows, meta}이고 meta에 이 프로그램의 코드가 들어간다(대시보드의 출처 패널에서 볼 수 있음).
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import clean, ledger_frames, read_settings  # noqa: E402

HERE = Path(__file__).parent
CODE = (HERE / 'build_dashboard_data.py').read_text(encoding='utf-8') + '\n# ---- wioe_common.py ----\n' + (HERE / 'wioe_common.py').read_text(encoding='utf-8')


def num(v, kind=float):
    try:
        if v is None or (isinstance(v, float) and v != v) or v == '':
            return None
        return kind(v)
    except (TypeError, ValueError):
        return None


def text(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.strftime('%Y-%m-%d')
    return clean(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    L = ledger_frames(a.ledger)
    st = read_settings(a.ledger)
    group = {v['std']: v['group'] for v in st['channels'].values() if v['std']}
    src = Path(a.ledger).name

    def dump(name, rows, note):
        meta = [{'label': '입력 파일', 'value': f'{src}'}, {'label': '설명', 'value': note}, {'label': 'build_dashboard_data.py', 'value': CODE, 'type': 'code', 'lang': 'python'}]
        (out / f'{name}.json').write_text(json.dumps({'rows': rows, 'meta': meta}, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
        return len(rows)

    def led(df):
        return [{'일자': r.일자.strftime('%Y-%m-%d'), '년월': r.년월, '주차': r.주차, '판매처': r.판매처, '목표그룹': group.get(r.판매처, r.판매처),
                 '주문번호': r.주문번호, '상품명': r.상품명, '수량': int(r.수량), '금액': int(r.금액)} for r in df.itertuples()]

    counts = {}
    counts['sales'] = dump('sales', led(L['매출']), '원장 매출 시트. 목표그룹은 설정_판매처 기준.')
    counts['returns'] = dump('returns', led(L['반품']), '원장 반품 시트. 일자는 원래 주문일(기본, 설정_기타의 반품·취소 일자 기준).')
    counts['cancels'] = dump('cancels', led(L['취소']), '원장 취소 시트. 일자는 원래 주문일(기본, 설정_기타의 반품·취소 일자 기준).')
    p = L['상품']
    counts['products'] = dump('products', [{'상품명': clean(r.상품명), '시즌': clean(r.시즌), '판매가': num(r.판매가, int), '원가': num(r.원가)} for r in p.itertuples() if clean(r.상품명)], '원장 상품 시트.')
    s = L['입고']
    counts['stock_hist'] = dump('stock_hist', [{'시즌': clean(r.시즌), '상품명': clean(r.상품명), '차수': clean(r.차수), '수량': num(r.수량, int) or 0, '입고일': text(r.입고일), '출처': clean(r.출처)} for r in s.itertuples() if clean(r.상품명)], '원장 입고 시트.')
    s = L['협찬']
    counts['sponsor_hist'] = dump('sponsor_hist', [{'시즌': clean(r.시즌), '상품명': clean(r.상품명), '수량': num(r.수량, int) or 0, '일자': text(r.일자), '메모': clean(r.메모), '출처': clean(r.출처)} for r in s.itertuples() if clean(r.상품명)], '원장 협찬 시트.')
    t = L['월목표']
    rows = []
    for r in t.to_dict('records'):
        ym = text(r['년월'])[:7]
        if not ym or not clean(r['목표그룹']):
            continue
        rows.append({'년월': ym, '목표그룹': clean(r['목표그룹']), '목표': num(r['목표'], int) or 0, '수수료율': num(r['수수료율']), '정산주기': clean(r['정산주기']),
                     'MD PLAN 실적': num(r['MD PLAN 실적'], int), '출처': clean(r['출처'])})
    counts['targets_hist'] = dump('targets_hist', rows, '원장 월목표 시트. 같은 달·판매처가 여러 줄이면 아래 줄이 쓰임.')
    c = L['시즌시트대조']
    counts['season_sheet'] = dump('season_sheet', [{'상품명': clean(r['상품명']), '시즌': clean(r['시즌']), '시트 판매 합계': num(r['시트 판매 합계'], int)} for r in c.to_dict('records') if clean(r['상품명'])], '판매데이터.xlsx 시즌 시트의 판매 합계 (처음 이관 때 값, 대조용).')
    g = L['업로드기록']
    logs = [{'일시': text(r['일시']), '작업': clean(r['작업']), '파일': clean(r['파일']), '매출': num(r['매출'], int), '반품': num(r['반품'], int), '취소': num(r['취소'], int),
             '확인 필요': num(r['확인 필요'], int), '제외': num(r['제외'], int), '메모': clean(r['메모'])} for r in g.to_dict('records') if clean(r['일시'])]
    logs = list(reversed(logs))
    logs.sort(key=lambda x: x['일시'], reverse=True)
    counts['imports'] = dump('imports', logs, '원장 업로드기록 시트 (최근 순).')
    print(json.dumps({'out': str(out), 'rows': counts, 'sales_total': int(L['매출']['금액'].sum())}, ensure_ascii=False))


if __name__ == '__main__':
    main()
