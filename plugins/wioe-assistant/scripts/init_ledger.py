"""기존 엑셀 3개로 위오이 원장을 처음 만든다.

사용: python init_ledger.py --sales "매출 데이터.xlsx" --stock "판매데이터.xlsx" --plan "WIOE 2026 MD PLAN.xlsx" --out <폴더>
- 매출 데이터.xlsx: 매출(raw)·반품(raw)·취소(raw) 시트 (앞 6열: 일자, 주문번호, 판매처, 상품명(옵션), 수량, 금액)
- 판매데이터.xlsx: 시즌 시트(상품명·판매가·원가·1차~N차·협찬·합계 판매)와 원가 시트
- MD PLAN: 'N월 매출' 시트의 판매처 표 (판매처, 목표, 합계, …, 수수료, 평균수수료, 정산 주기)
금액·이름은 기록된 값을 그대로 옮기고, 판매처 표기만 통일한다(zvzo→ZVZO, 29cm→29CM).
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.styles import Font, PatternFill

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import SHEETS, LEDGER_NAME, clean, to_date, week_label, now_str  # noqa: E402

CH_FIX = {'zvzo': 'ZVZO', '29cm': '29CM'}
PLAN_MAP = {'공홈/국내': '공홈/국내', 'W Concept': 'w컨셉', 'w컨셉': 'w컨셉', '29cm': '29CM', '29CM': '29CM', '지그재그': '지그재그',
            '퀸잇': '퀸잇', '바바더닷컴': '바바더닷컴', '더현대닷컴': '더현대닷컴', '무신사': '무신사', '시야쥬 오프라인': '시야쥬', '하고': '하고'}

DEFAULT_CHANNELS = [
    # 파일 표기, 표준 판매처, 목표그룹, 금액 열, 비고
    ('W컨셉', 'w컨셉', 'w컨셉', '총금액', '대행사 발주서 쇼핑몰명'),
    ('29CM', '29CM', '29CM', '판매가', '대행사 발주서. 기존 수기 기록이 판매가(쿠폰 전) 기준이라 맞춤 — 매출 기준 확정 후 변경'),
    ('지그재그-포스티', '지그재그', '지그재그', '총금액', '쿠폰 사용 건 실결제액은 발주서에 없음 → 확인 목록에서 금액 수정'),
    ('무신사', '무신사', '무신사', '총금액', '대행사 발주서'),
    ('퀸잇', '퀸잇', '퀸잇', '총금액', '대행사 발주서'),
    ('바바더닷컴', '바바더닷컴', '바바더닷컴', '총금액', '대행사 발주서'),
    ('더현대닷컴', '더현대닷컴', '더현대닷컴', '총금액', '대행사 발주서'),
    ('[W컨셉 주문내역 파일]', 'w컨셉', 'w컨셉', '금액', 'W컨셉 관리자에서 받은 주문내역'),
    ('[29CM 주문상품 내역 파일]', '29CM', '29CM', '판매액', '29CM 관리자에서 받은 주문상품 내역 (판매가×수량, 쿠폰 전)'),
    ('[ZVZO 주문 목록 파일]', 'ZVZO', '공홈/국내', '판매 금액', 'ZVZO 주문 목록. 취소 완료는 제외'),
    ('자사몰', '자사몰', '공홈/국내', '', '원장 매출 시트에 직접 입력'),
    ('ZVZO', 'ZVZO', '공홈/국내', '', ''),
    ('w컨셉', 'w컨셉', 'w컨셉', '', ''),
    ('지그재그', '지그재그', '지그재그', '', ''),
    ('시야쥬', '시야쥬', '시야쥬', '', '오프라인'),
    ('하고', '하고', '하고', '', ''),
    ('수주회', '수주회', '수주회', '', ''),
    ('무신사테라스', '무신사테라스', '무신사테라스', '', ''),
]
DEFAULT_SIZES = [('SHORT', 'S'), ('NONE', 'FREE')]
DEFAULT_ALIAS = [('골지 퍼 머플러_그레이', 'Ribbed Fur Muffler_Grey'), ('골지 퍼 머플러_브라운', 'Ribbed Fur Muffler_Brown')]
DEFAULT_OTHER = [
    ('대시보드 주소', '', '처음 설정에서 만든 대시보드 링크. Claude가 갱신할 때 씀'),
    ('재고 부족 기준', 3, '현재고가 이 수 이하이면 재고 부족으로 표시'),
    ('매출 금액 기준', '기록된 주문금액 (확정 전)', '판매처별 금액 열은 설정_판매처에서 정함'),
    ('반품·취소 일자 기준', '주문일', '주문일 = 원래 주문일 (기존 수기 기록과 같음) / 처리일 = 반품·취소된 날'),
]


def ledger_rows(path, sheet, src_label):
    df = pd.read_excel(path, sheet_name=sheet, dtype=object).iloc[:, :6]
    df.columns = ['일자', '주문번호', '판매처', '상품명', '수량', '금액']
    out = []
    for r in df.itertuples(index=False):
        d = to_date(r.일자)
        if d is None:
            continue
        no = clean(r.주문번호)
        if no.endswith('.0'):
            no = no[:-2]
        ch = clean(r.판매처)
        ch = CH_FIX.get(ch, ch)
        amt = r.금액
        if isinstance(amt, str) and amt.startswith('='):
            amt = eval(amt[1:], {'__builtins__': {}})  # 원본에 '=59000-17700' 같은 수식이 있음
        out.append({'일자': d, '년월': d.strftime('%Y-%m'), '주차': week_label(d), '판매처': ch, '주문번호': no,
                    '상품명': clean(r.상품명), '수량': int(float(r.수량)), '금액': int(round(float(amt))), '출처': src_label, '등록일시': now_str()})
    return out


def season_data(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    prods, stock, spons, check = {}, [], [], []
    for ws in wb.worksheets:
        if ws.title in ('원가', 'Sheet2'):
            continue
        rows = list(ws.iter_rows(values_only=True))
        h, h3 = rows[1], rows[2]
        idx = {str(v).strip(): i for i, v in enumerate(h) if v is not None}
        rounds = [(i, str(v)) for i, v in enumerate(h) if v is not None and re.fullmatch(r'\d+차', str(v))]
        sp = idx.get('협찬')
        sale_col = [i for i, v in enumerate(h3) if v == '판매'][0]
        for r in rows[3:]:
            name = r[0]
            if not isinstance(name, str) or '_' not in name or not isinstance(r[1], (int, float)) or r[1] < 1000:
                continue
            name = clean(name)
            cost = round(float(r[2]), 2) if isinstance(r[2], (int, float)) else None
            prods[name] = {'상품명': name, '시즌': ws.title, '판매가': int(r[1]), '원가': cost, '비고': ''}
            for i, lab in rounds:
                v = r[i]
                if isinstance(v, (int, float)) and v != 0:
                    stock.append({'입고일': None, '시즌': ws.title, '상품명': name, '차수': lab, '수량': int(v), '출처': '판매데이터.xlsx', '등록일시': now_str()})
            if sp is not None and isinstance(r[sp], (int, float)) and r[sp] != 0:
                spons.append({'일자': None, '시즌': ws.title, '상품명': name, '수량': int(r[sp]), '메모': '', '출처': '판매데이터.xlsx', '등록일시': now_str()})
            sv = r[sale_col]
            check.append((name, ws.title, int(sv) if isinstance(sv, (int, float)) else 0))
    for r in wb['원가'].iter_rows(min_row=2, values_only=True):
        n = clean(r[0])
        if n in prods and prods[n]['원가'] is None and isinstance(r[1], (int, float)):
            prods[n]['원가'] = float(r[1])
    agg = {}
    for name, season, n in check:
        a = agg.setdefault(name, {'상품명': name, '시즌': [], '시트 판매 합계': 0})
        a['시즌'].append(season)
        a['시트 판매 합계'] += n
    checks = [{**a, '시즌': ', '.join(a['시즌'])} for a in agg.values()]
    return list(prods.values()), stock, spons, checks


def plan_targets(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for name in wb.sheetnames:
        m = re.fullmatch(r'(\d+)월 매출', name)
        if not m:
            continue
        mon = int(m.group(1))
        started = False
        for r in wb[name].iter_rows(min_row=1, max_row=25, min_col=10, max_col=18, values_only=True):
            if r[0] == '판매처':
                started = True
                continue
            if not started:
                continue
            if r[0] == '합계':
                break
            if r[0] not in PLAN_MAP or not isinstance(r[1], (int, float)):
                continue
            out.append({'년월': f'2026-{mon:02d}', '목표그룹': PLAN_MAP[r[0]], '목표': int(r[1]),
                        '수수료율': float(r[6]) if isinstance(r[6], (int, float)) else None,
                        '정산주기': r[8] if r[8] in ('익월 10일', '3일 마다') else '',
                        'MD PLAN 실적': int(r[2]) if isinstance(r[2], (int, float)) else None, '출처': Path(path).name, '등록일시': now_str()})
    return out


def write_ledger(out_path, data):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '사용법'
    guide = [
        '위오이 원장 — 매출·재고의 기준 파일입니다. 대시보드는 이 파일을 그대로 보여줍니다.',
        '',
        '· 발주서는 Claude 채팅에 올려 "발주서 정리해줘"라고 하면 확인 후 이 파일에 추가됩니다.',
        '· 월목표·입고·협찬·자사몰 매출은 Claude에게 말로 넣어달라고 하면 미리보기를 보여주고 확인 후 넣어줘요 (예: "12월 W컨셉 목표 3천만 원 넣어줘").',
        '· 이 파일에 직접 입력해도 됩니다. 입력·저장 후 엑셀을 닫고 Claude에게 "대시보드 갱신해줘"라고 하세요.',
        '· Claude가 원장을 고칠 때는 이 파일을 엑셀에서 닫아 두세요. 열려 있으면 Claude가 멈추고 안내해요.',
        '· 자사몰 주문은 매출 시트 맨 아래에 일자·판매처(자사몰)·주문번호·상품명·수량·금액만 적으면 됩니다 (년월·주차는 비워도 됨).',
        '· 상품명은 "상품명_색상_사이즈" 형식 (예: Rinda Fur Half Coat_Ivory_FREE).',
        '· 설정_ 시트: 판매처 이름 통일, 사이즈 변환, 상품명 별칭. 새 표기가 생기면 한 줄 추가하세요.',
        '· 변경 전 원장은 "원장_백업" 폴더에 시각별로 남습니다. 잘못 반영했으면 Claude에게 "방금 거 되돌려줘".',
        '· 열 이름과 시트 이름은 바꾸지 마세요.',
    ]
    for i, t in enumerate(guide, 1):
        ws.cell(i, 1, t)
    ws.column_dimensions['A'].width = 110
    head = Font(bold=True)
    fill = PatternFill('solid', fgColor='EEEEEE')
    for name, cols in SHEETS.items():
        s = wb.create_sheet(name)
        for i, c in enumerate(cols, 1):
            cell = s.cell(1, i, c)
            cell.font = head
            cell.fill = fill
            s.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 40 if c in ('상품명', '비고', '설명', '메모', '파일', '파일 상품명 (사이즈 제외)', '정식 상품명 (사이즈 제외)') else 14
        s.freeze_panes = 'A2'
        for ri, row in enumerate(data.get(name, []), 2):
            for ci, c in enumerate(cols, 1):
                v = row.get(c) if isinstance(row, dict) else row[ci - 1]
                cell = s.cell(ri, ci, v)
                if c in ('일자', '입고일') and isinstance(v, (dt.date, dt.datetime)):
                    cell.number_format = 'yyyy-mm-dd'
                if c == '주문번호':
                    cell.number_format = '@'
    wb.save(out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sales', required=True)
    ap.add_argument('--stock', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--out', required=True, help='원장을 만들 폴더')
    a = ap.parse_args()
    out = Path(a.out) / LEDGER_NAME
    if out.exists():
        sys.exit(f'이미 원장이 있습니다: {out}  (덮어쓰지 않음)')
    sales = ledger_rows(a.sales, '매출(raw)', Path(a.sales).name)
    rets = ledger_rows(a.sales, '반품(raw)', Path(a.sales).name)
    canc = ledger_rows(a.sales, '취소(raw)', Path(a.sales).name)
    prods, stock, spons, checks = season_data(a.stock)
    targets = plan_targets(a.plan)
    log = [{'일시': now_str(), '작업': '원장 처음 만들기', '파일': f'{Path(a.sales).name}, {Path(a.stock).name}, {Path(a.plan).name}',
            '매출': len(sales), '반품': len(rets), '취소': len(canc), '확인 필요': 0, '제외': 0, '메모': '기존 기록을 그대로 옮김'}]
    data = {'매출': sales, '반품': rets, '취소': canc, '상품': prods, '입고': stock, '협찬': spons, '월목표': targets, '시즌시트대조': checks, '업로드기록': log,
            '설정_판매처': DEFAULT_CHANNELS, '설정_사이즈': DEFAULT_SIZES, '설정_별칭': DEFAULT_ALIAS, '설정_기타': DEFAULT_OTHER}
    write_ledger(out, data)
    print(f'원장을 만들었습니다: {out}')
    print(f'매출 {len(sales)}행 (금액 합계 {sum(r["금액"] for r in sales):,}원), 반품 {len(rets)}행, 취소 {len(canc)}행')
    print(f'상품 {len(prods)}개, 입고 {len(stock)}행, 협찬 {len(spons)}행, 월목표 {len(targets)}행')


if __name__ == '__main__':
    main()
