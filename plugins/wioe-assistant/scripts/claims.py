"""반품·취소 반영: 채널의 반품/취소 엑셀이나 대화로 받은 반품·취소를 원장 매출과 맞춰 보고, 확인 후 반품·취소 시트에 넣는다.

1) 확인 목록 (원장은 바뀌지 않음)
   python claims.py plan --ledger <원장.xlsx> [--files <파일1> <파일2> ...] [--items items.json] --out claims_review.json
       [--file-kind "<파일 이름>=반품|취소"] [--file-channel "<파일 이름>=<판매처>"]   (자동 판별이 안 될 때만, 여러 번 가능)
2) 반영 (확인 받은 뒤)
   python claims.py apply --review claims_review.json [--decisions decisions.json]

items.json (대화로 받은 반품·취소) = {"items": [ {...}, ... ]}
  {"구분":"반품", "판매처":"w컨셉", "주문번호":"Z15340056"}                         주문번호만 있으면 그 주문의 상품을 찾음
  {"구분":"취소", "판매처":"29CM", "주문번호":"ORD…", "상품명":"Rinda", "수량":1}    상품명은 일부만 써도 됨 (주문에 상품이 여럿일 때)
  {"구분":"반품", "판매처":"지그재그", "상품명":"Heart Quilting Fleece Jacket_Beige", "주문일":"2026-11-21"}
                                                                                    주문번호 없으면 판매처·상품명·주문일로 원장 매출에서 후보를 찾음
  {"구분":"반품", "판매처":"시야쥬", "상품명":"…_FREE", "수량":1, "금액":59000, "주문일":"2026-11-30", "직접 입력":true}
                                                                                    원장 매출에 없는 건을 그대로 넣을 때 (사용자가 원할 때만)
  공통 선택: "처리일"(반품·취소된 날, 일자 기준이 '처리일'일 때 씀), "메모"

decisions.json = {"결정": {"3": {"처리":"add"}, "5": {"처리":"skip"}, "7": {"처리":"add", "후보":2}, "9": {"처리":"add", "금액":62100, "일자":"2026-12-01"}}}
  처리: add(넣기) / skip(넣지 않음) / hold(보류) · 후보: 확인 목록에 나온 후보 번호 · 바꿀 수 있는 값: 구분, 상품명, 수량, 금액, 일자
  결정이 없는 줄은 확인 목록의 '기본 처리'를 따른다.

원칙 (기존 수기 기록 867건과 같은 방식):
- 같은 주문 판정은 발주서와 같다: (판매처, 주문번호, 상품명). 16자리 이상 숫자 주문번호는 앞 13자리로 비교.
- 원장 매출에서 원래 주문을 찾아 그 줄의 일자·금액을 그대로 쓴다 (수량이 일부면 금액을 수량 비율로 나눔).
- 일자 기준은 원장 설정_기타의 '반품·취소 일자 기준' (기본 '주문일' = 원래 주문일. '처리일'이면 반품·취소된 날).
- 이미 반품·취소 시트에 있는 줄은 건너뛴다. 원장 매출에 없는 주문은 보류하고 묻는다.
개인정보 열(주문자·수취인·전화·주소·배송메시지 등)은 읽지 않는다.
"""
import argparse
import datetime as dt
import json
import re
import sys
import warnings
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
import pandas as pd

warnings.filterwarnings('ignore', category=UserWarning, module='openpyxl')

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import (EXIT_LOCKED, LOCKED_MSG, SIZES, append_rows, backup, clean, excel_open, file_hash, guard,  # noqa: E402
                         ledger_frames, now_str, order_key, read_settings, to_date, to_num, week_label)

SHEET = {'반품': '반품', '취소': '취소'}
DATE_SETTING = '반품·취소 일자 기준'

# 채널 파일 형식 (첫 행 열 이름으로 판별). 금액은 원장 매출에서 원래 주문을 못 찾았을 때만 쓴다.
FORMATS = {
    'wconcept_return': {'label': 'W컨셉 반품내역', 'need': {'반품접수일시', '주문번호', '주문상세번호', '상품명'}, 'channel': 'w컨셉', 'kind': '반품',
                        'no': '주문번호', 'name': '상품명', 'opt': '옵션1', 'qty': '수량', 'amount': ['판매가합계', '판매가'],
                        'order_date': '주문일시', 'done_date': ['반품완료일시', '반품접수일시']},
    'wconcept_cancel': {'label': 'W컨셉 취소완료내역', 'need': {'결제일시', '주문번호', '취소일시', '상품명'}, 'channel': 'w컨셉', 'kind': '취소',
                        'no': '주문번호', 'name': '상품명', 'opt': '옵션1', 'qty': '수량', 'amount': ['금액'],
                        'order_date': '결제일시', 'done_date': ['취소일시'], 'status': ['주문상태']},
    'musinsa_claim': {'label': '무신사 클레임(반품·취소)', 'need': {'클레임상태', '주문번호', '일련번호', '환불여부', '상품명', '옵션'}, 'channel': '무신사', 'kind': None,
                      'no': '주문번호', 'name': '상품명', 'opt': '옵션', 'qty': '수량', 'amount': ['입금액', '환불금액'],
                      'order_date': None, 'done_date': ['최종처리일', '요청일시'], 'status': ['주문상태', '클레임상태', '환불여부']},
    'zigzag_return': {'label': '지그재그 반품', 'need': {'반품요청일', '상품주문번호', '주문번호', '상품명'}, 'channel': '지그재그', 'kind': '반품',
                      'no': '주문번호', 'name': '상품명', 'opt': '옵션정보', 'qty': '수량', 'amount': ['상품주문액 (원)', '상품가격 (원)'],
                      'order_date': '주문일시', 'done_date': ['반품완료일', '반품승인일', '반품요청일'], 'status': ['주문상태']},
    'zigzag_cancel': {'label': '지그재그 취소', 'need': {'취소요청일', '상품주문번호', '주문번호', '상품명'}, 'channel': '지그재그', 'kind': '취소',
                      'no': '주문번호', 'name': '상품명', 'opt': '옵션정보', 'qty': '수량', 'amount': ['상품주문액 (원)', '상품가격 (원)'],
                      'order_date': '주문일시', 'done_date': ['취소완료일', '취소요청일'], 'status': ['주문상태']},
}
# 처음 보는 채널 파일: 열 이름 후보로 읽는다 (판매처·구분은 파일 이름이나 --file-channel/--file-kind로)
GENERIC = {'no': ['주문번호', '주문코드', '주문번호(쇼핑몰)', '오더번호'], 'name': ['상품명', '상품 이름', '품목명'],
           'opt': ['옵션', '옵션1', '옵션명', '옵션정보', '옵션(수집)', '옵션 정보'], 'qty': ['반품수량', '취소수량', '클레임수량', '수량'],
           'amount': ['환불금액', '취소금액', '반품금액', '실 판매액', '판매액', '총금액', '금액', '결제금액', '판매가'],
           'order_date': ['주문일시', '주문일', '주문일자', '결제일시'],
           'done_date': ['반품완료일시', '반품완료일', '취소완료일시', '취소완료일', '취소일시', '처리일', '완료일', '요청일시', '접수일'],
           'status': ['주문상태', '클레임상태', '처리상태', '상태']}
DONE_WORDS = ('완료', '환불함')
PENDING_NAME = '반품취소_보류.json'


def pending_path(ledger):
    return Path(ledger).parent / PENDING_NAME


def claim_key(r):
    return (r['구분'], r['판매처'], order_key(r['주문번호']), r['상품명'])
STOP_WORDS = ('철회', '거부', '반려', '불가')


def parse_size(opt):
    s = clean(opt)
    if ']' in s:
        s = s[s.find(']') + 1:]
    s = s.replace(':', '/').replace('_', '/')
    return s.split('/')[-1].strip()


def raw_no(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = str(int(v)) if float(v).is_integer() else str(v)
        return s, len(s) > 15
    return clean(v), False


def first(r, cols):
    for c in cols or []:
        if c in r and clean(r.get(c)) not in ('', '-'):
            return r.get(c)
    return None


def kv_arg(values):
    out = {}
    for s in values or []:
        if '=' in s:
            k, v = s.rsplit('=', 1)
            out[Path(k.strip()).name] = v.strip()
    return out


def guess_channel(fname, settings):
    low = fname.lower().replace(' ', '')
    names = {}
    for k, ch in settings['channels'].items():
        names[k.strip('[]').split(' ')[0].lower().replace(' ', '')] = ch['std']
        names[ch['std'].lower().replace(' ', '')] = ch['std']
    hits = {v for k, v in names.items() if k and k in low}
    return hits.pop() if len(hits) == 1 else ''


def guess_kind(fname, statuses=''):
    for src in (fname, statuses):
        has_r, has_c = '반품' in src or '환불' in src, '취소' in src
        if has_r and not has_c:
            return '반품'
        if has_c and not has_r:
            return '취소'
    return ''


def product_name(name, opt, settings):
    base = settings['alias'].get(name, name)
    size_raw = parse_size(opt)
    size = settings['sizes'].get(size_raw.upper(), size_raw.upper() if size_raw.upper() in SIZES else size_raw)
    return f'{base}_{size}' if size else base


def read_file(path, settings, kinds, channels):
    df = pd.read_excel(path, dtype=object)
    cols = set(map(str, df.columns))
    fname = Path(path).name
    fmt_key = next((k for k, f in FORMATS.items() if f['need'] <= cols), None)
    if fmt_key:
        f = dict(FORMATS[fmt_key])
    else:
        pick = lambda cands: [c for c in cands if c in cols]  # noqa: E731
        f = {'label': '처음 보는 형식 (열 이름으로 읽음)', 'no': (pick(GENERIC['no']) or [None])[0], 'name': (pick(GENERIC['name']) or [None])[0],
             'opt': (pick(GENERIC['opt']) or [None])[0], 'qty': (pick(GENERIC['qty']) or [None])[0], 'amount': pick(GENERIC['amount']),
             'order_date': (pick(GENERIC['order_date']) or [None])[0], 'done_date': pick(GENERIC['done_date']), 'status': pick(GENERIC['status']),
             'channel': '', 'kind': None}
        if not f['no'] or not f['name']:
            return None, [], f'반품·취소 파일로 읽지 못함 — 주문번호·상품명 열이 없음 (첫 행 열: {", ".join(list(map(str, df.columns))[:8])} …)'
    channel = channels.get(fname) or f['channel'] or guess_channel(fname, settings)
    std = {c['std'] for c in settings['channels'].values()}
    if channel and channel not in std:
        channel = next((s for s in std if s.lower() == channel.lower()), channel)
    if not channel:
        return None, [], f'판매처를 알 수 없음 ({f["label"]}) — 어느 채널 파일인지 알려주세요'
    rows = []
    for i, r in enumerate(df.to_dict('records'), start=2):
        name = clean(r.get(f['name']))
        no, numeric = raw_no(r.get(f['no']))
        if not name and not no:
            continue
        status = ' / '.join(clean(r.get(c)) for c in (f.get('status') or []) if clean(r.get(c)))
        kind = kinds.get(fname) or f['kind'] or guess_kind(fname, status)
        qty = to_num(r.get(f['qty'])) if f['qty'] in cols else 1  # 수량 열이 없는 파일(무신사)은 1개
        amount = to_num(first(r, f['amount']))
        odate = to_date(r.get(f['order_date'])) if f['order_date'] else None
        if odate is None and channel == '무신사' and re.match(r'^20\d{6}', no):  # 무신사 주문번호 앞 8자리 = 주문일
            odate = to_date(f'{no[:4]}-{no[4:6]}-{no[6:8]}')
        ddate = to_date(first(r, f['done_date']))
        if f['label'] == 'W컨셉 반품내역':
            status = '반품완료' if clean(r.get('반품완료일시')) else '반품 접수 (완료 전)'
        rows.append({'출처': fname, '행': i, '형식': f['label'], '구분': kind, '판매처': channel, '주문번호': no, '주문번호숫자': numeric,
                     '상품명': product_name(name, r.get(f['opt']) if f['opt'] else '', settings), '원본 상품명': name,
                     '수량': int(qty) if qty else None, '파일 금액': int(round(amount)) if amount is not None else None,
                     '주문일': odate.isoformat() if odate else '', '처리일': ddate.isoformat() if ddate else '', '상태': status})
    return f['label'], rows, None


def chat_rows(items):
    rows = []
    for k, it in enumerate(items, start=1):
        rows.append({'출처': '대화 입력', '행': k, '형식': '대화', '구분': clean(it.get('구분')), '판매처': clean(it.get('판매처')),
                     '주문번호': clean(it.get('주문번호')), '주문번호숫자': False, '상품명': clean(it.get('상품명')), '원본 상품명': clean(it.get('상품명')),
                     '수량': int(to_num(it.get('수량'))) if to_num(it.get('수량')) else None,
                     '파일 금액': int(to_num(it.get('금액'))) if to_num(it.get('금액')) is not None else None,
                     '주문일': (to_date(it.get('주문일') or it.get('일자')) or '') and to_date(it.get('주문일') or it.get('일자')).isoformat(),
                     '처리일': (to_date(it.get('처리일')) or '') and to_date(it.get('처리일')).isoformat(),
                     '상태': '', '직접 입력': bool(it.get('직접 입력')), '부분 이름': not it.get('직접 입력'), '메모': clean(it.get('메모'))})
    return rows


def pretty(name):
    parts = name.split('_')
    if len(parts) >= 3:
        return f"{'_'.join(parts[:-2])} {parts[-2]}({parts[-1]})"
    if len(parts) == 2:
        return f'{parts[0]} {parts[1]}'
    return name


def sentence(i, basis):
    """사용자에게 그대로 보여줄 확인 문장."""
    od = to_date(i.get('주문일'))
    when = f'{od.month}/{od.day} 주문된 ' if od else ''
    qty = f"{i['수량']}개를 " if i.get('수량') else ''
    amt = f"{i['금액']:,}원 — {i['금액 출처']}" if isinstance(i.get('금액'), int) else '금액 미정'
    no = f"주문번호 {i['주문번호']}, " if i.get('주문번호') else ''
    tail = ''
    if basis == '처리일' and i.get('일자'):
        dd = to_date(i['일자'])
        tail = f' {dd.month}/{dd.day} 날짜로 기록합니다.' if dd else ''
    return f"{when}{i.get('판매처') or '판매처 미정'} {pretty(i.get('상품명') or '')} {qty}{i.get('구분') or '반품/취소(미정)'} 처리하겠습니다. ({no}{amt}){tail}"


def plan(a):
    if excel_open(a.ledger):
        print(LOCKED_MSG)
        sys.exit(EXIT_LOCKED)
    settings = read_settings(a.ledger)
    basis = clean(settings['other'].get(DATE_SETTING)) or '주문일'
    L = ledger_frames(a.ledger)
    sales = L['매출']
    std_channels = {c['std'] for c in settings['channels'].values()}

    sale_rows = defaultdict(list)       # (판매처, 주문키, 상품명) → 매출 줄들
    by_order = defaultdict(list)        # (판매처, 주문키) → 매출 줄들
    for r in sales.itertuples():
        x = {'일자': r.일자.isoformat(), '판매처': r.판매처, '주문번호': r.주문번호, '상품명': r.상품명, '수량': int(r.수량), '금액': int(r.금액)}
        sale_rows[(r.판매처, order_key(r.주문번호), r.상품명)].append(x)
        by_order[(r.판매처, order_key(r.주문번호))].append(x)
    claimed = {s: Counter((r.판매처, order_key(r.주문번호), r.상품명) for r in L[s].itertuples()) for s in ('반품', '취소')}

    files, rows, errors = [], [], []
    kinds, chans = kv_arg(a.file_kind), kv_arg(a.file_channel)
    for f in a.files or []:
        label, rs, err = read_file(f, settings, kinds, chans)
        files.append({'파일': Path(f).name, '형식': label or '알 수 없음', '행 수': len(rs)})
        if err:
            errors.append({'파일': Path(f).name, '문제': err})
        rows.extend(rs)
    pend_file = pending_path(a.ledger)
    pending = json.loads(pend_file.read_text(encoding='utf-8')) if pend_file.exists() else []
    if pending:
        have = {claim_key(r) for r in rows}
        pend_rows = [dict(p, 지난보류=True) for p in pending if claim_key(p) not in have]
        if pend_rows:
            files.append({'파일': f'지난 보류 ({PENDING_NAME})', '형식': '지난번에 보류한 반품·취소', '행 수': len(pend_rows)})
        rows.extend(pend_rows)
    if a.items:
        items_in = json.loads(Path(a.items).read_text(encoding='utf-8')).get('items', [])
        rows.extend(chat_rows(items_in))
        files.append({'파일': '대화 입력', '형식': '대화', '행 수': len(items_in)})

    used = Counter()       # 이번 목록에서 이미 짝지은 매출 줄 수 (같은 주문이 두 파일에 있을 때 대비)
    seen = Counter()
    items = []
    for r in rows:
        raw = {k: v for k, v in r.items() if k != '지난보류'}
        flags, cands, default, kind = [], [], 'add', 'ready'
        if r.get('지난보류'):
            flags.append(f"지난번에 보류한 줄 ({r['출처']})")
        sale = None
        if r['구분'] not in SHEET:
            flags.append('반품인지 취소인지 알 수 없음')
            default = 'hold'
        if r['판매처'] and r['판매처'] not in std_channels:
            flags.append(f'설정에 없는 판매처 "{r["판매처"]}"')
            default = 'hold'
        name = r['상품명']
        key = (r['판매처'], order_key(r['주문번호']), name)

        # 1) 원래 주문 찾기
        if r.get('직접 입력'):
            pass
        elif r['주문번호']:
            exact = sale_rows.get(key, [])
            if not exact:
                same_order = by_order.get(key[:2], [])
                if r.get('부분 이름') and name:
                    same_order = [x for x in same_order if name.lower() in x['상품명'].lower()]
                names = sorted({x['상품명'] for x in same_order})
                if len(names) == 1:
                    if name and names[0] != name:
                        flags.append(f'원장 상품명 "{names[0]}"(으)로 맞춤 (받은 이름: {name})')
                    name = names[0]
                    key = key[:2] + (name,)
                    exact = sale_rows.get(key, [])
                elif len(names) > 1:
                    cands = [x for x in same_order]
            if exact:
                sale = exact
        else:
            # 주문번호 없음 (대화): 판매처·상품명·주문일로 후보 찾기
            pool = [x for lst in sale_rows.values() for x in lst
                    if (not r['판매처'] or x['판매처'] == r['판매처']) and name and name.lower() in x['상품명'].lower()
                    and (not r['주문일'] or x['일자'] == r['주문일'])]
            pool = [x for x in pool if not sum(claimed[s][(x['판매처'], order_key(x['주문번호']), x['상품명'])] for s in claimed)]
            if len(pool) == 1:
                sale = [pool[0]]
                key = (pool[0]['판매처'], order_key(pool[0]['주문번호']), pool[0]['상품명'])
                name = pool[0]['상품명']
                r['주문번호'] = pool[0]['주문번호']
                r['판매처'] = pool[0]['판매처']
            else:
                cands = sorted(pool, key=lambda x: x['일자'], reverse=True)

        # 2) 이미 기록됐는지
        seen[(r['출처'], r['구분'], key)] += 1
        occ = seen[(r['출처'], r['구분'], key)]
        in_this = claimed.get(r['구분'], Counter())[key] if r['구분'] in SHEET else 0
        in_other = sum(v[key] for s, v in claimed.items() if s != r['구분'])
        if r['주문번호'] and occ <= in_this:
            kind, default = 'existing', 'skip'
        elif r['주문번호'] and in_other and occ <= in_this + in_other:
            other = '취소' if r['구분'] == '반품' else '반품'
            flags.append(f'이 주문은 이미 {other} 시트에 있음 — 같은 건이면 넣지 않음')
            default = 'skip'
        elif r.get('직접 입력'):
            flags.append('원장 매출과 맞추지 않고 그대로 넣는 건 (직접 입력)')
            if not (r['주문일'] and r['파일 금액'] is not None and r['판매처'] and name):
                flags.append('일자·금액·판매처·상품명 중 빠진 값이 있음')
                default = 'hold'
        elif sale:
            left = len(sale) - in_this - in_other - used[key]
            if left <= 0 and r['출처'] != '대화 입력' and occ > 1 and used[key]:
                kind, default = 'existing', 'skip'
                flags.append('같은 건이 함께 올린 다른 파일에도 있음 (한 번만 셈)')
            elif left <= 0:
                flags.append('원장 매출의 이 주문은 이미 모두 반품·취소 처리됨')
                default = 'hold'
        elif cands:
            flags.append(f'원장 매출에서 후보 {len(cands)}건 — 어느 주문인지 골라주세요')
            default = 'hold'
        else:
            flags.append('원장 매출에 없는 주문 — 발주서를 아직 정리하지 않았거나, 매출로 들어가지 않은 주문일 수 있음')
            default = 'hold'

        # 3) 상태
        st = r['상태']
        if st and any(w in st for w in STOP_WORDS):
            flags.append(f'상태가 "{st}" — 반품·취소가 철회·거부된 건')
            default = 'skip'
        elif st and r['형식'] != '대화' and not any(w in st for w in DONE_WORDS):
            flags.append(f'상태가 "{st}" — 아직 완료 전일 수 있음')
        if r['주문번호숫자']:
            flags.append('주문번호가 숫자로 저장돼 끝자리가 바뀌었을 수 있음 (앞 13자리로 비교)')

        # 4) 넣을 값
        qty = r['수량'] or (sale[0]['수량'] if sale else None)
        if sale:
            s0 = sale[0]
            amount = int(round(s0['금액'] * qty / s0['수량'])) if (qty and s0['수량']) else s0['금액']
            if qty and qty > s0['수량']:
                flags.append(f'반품·취소 수량 {qty}개가 원래 주문 수량 {s0["수량"]}개보다 많음')
                default = 'hold'
            order_date, src_amount = s0['일자'], '원장 매출 금액'
            if r['파일 금액'] is not None and r['형식'] != '대화' and abs(r['파일 금액'] - amount) > 0:
                flags_note = f'참고: 파일 금액 {r["파일 금액"]:,}원 (원장 매출 금액 {amount:,}원을 씀)'
                r['참고'] = flags_note
        else:
            amount, order_date, src_amount = r['파일 금액'], r['주문일'], '파일 금액'
        if basis == '처리일':
            date = r['처리일'] or (dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat())
        else:
            date = order_date
        if r.get('지난보류') and flags == [flags[0]] and default == 'add':
            flags = []  # 이제 원장 매출과 맞춰져 문제 없음
        if kind != 'existing' and default == 'add' and (not date or amount is None or not qty):
            flags.append('일자·금액·수량을 정하지 못함')
            default = 'hold'
        if flags and kind != 'existing':
            kind = 'flag'
        if sale and kind != 'existing' and default == 'add':
            used[key] += 1
        items.append({'id': len(items) + 1, '구분': r['구분'], '상태 구분': kind, '확인': flags, '기본 처리': default,
                      '판매처': r['판매처'], '주문번호': r['주문번호'], '상품명': name, '수량': qty, '금액': amount, '금액 출처': src_amount,
                      '일자': date, '주문일': order_date, '처리일': r['처리일'], '상태': st, '출처': r['출처'], '행': r['행'], '형식': r['형식'],
                      '참고': r.get('참고', ''), '메모': r.get('메모', ''), '문장': '',
                      '후보': [{'번호': n + 1, **c} for n, c in enumerate(cands[:10])], '후보 수': len(cands), '원본': raw})

    for i in items:
        i['문장'] = sentence(i, basis)
    c = Counter(i['상태 구분'] for i in items)
    act = [i for i in items if i['상태 구분'] != 'existing']
    d = Counter(i['기본 처리'] for i in act)
    add = [i for i in act if i['기본 처리'] == 'add']
    review = {'만든 시각': dt.datetime.now().isoformat(timespec='seconds'), '원장': str(a.ledger), '원장 해시': file_hash(a.ledger),
              '일자 기준': basis, '보류 파일': str(pend_file), '파일': files, '읽지 못한 파일': errors, 'items': items,
              '요약': {'전체 줄': len(items), '이미 원장에 있음': c['existing'], '바로 넣을 줄': c['ready'], '확인 필요': c['flag'],
                     '기본: 넣기': d['add'], '기본: 넣지 않음': d['skip'], '기본: 보류': d['hold'],
                     '기본대로 넣으면 반품': sum(1 for i in add if i['구분'] == '반품'), '반품 금액': sum(i['금액'] or 0 for i in add if i['구분'] == '반품'),
                     '기본대로 넣으면 취소': sum(1 for i in add if i['구분'] == '취소'), '취소 금액': sum(i['금액'] or 0 for i in add if i['구분'] == '취소')}}
    Path(a.out).write_text(json.dumps(review, ensure_ascii=False, indent=1, default=str), encoding='utf-8')

    print(f'== 일자 기준: {basis} ({"원래 주문일 — 기존 수기 기록과 같음" if basis == "주문일" else "반품·취소된 날"}) ==')
    print('== 파일 ==')
    for f in files:
        print(f"- {f['파일']}: {f['형식']}, {f['행 수']}줄")
    for e in errors:
        print(f"- 읽지 못함: {e['파일']} — {e['문제']}")
    print('== 요약 ==')
    for k, v in review['요약'].items():
        print(f'- {k}: {v:,}' if isinstance(v, int) else f'- {k}: {v}')

    def line(i):
        return f"[{i['id']}] {i['문장']}"
    print('== 바로 넣을 줄 (사용자에게 이 문장 그대로 보여주고 "반영할까요?"라고 확인받은 뒤에만 apply) ==')
    for i in items:
        if i['상태 구분'] == 'ready':
            print(line(i) + (f"\n     · {i['참고']}" if i['참고'] else ''))
    print('== 확인 필요 ==')
    for i in items:
        if i['상태 구분'] == 'flag':
            print(line(i) + f" → 기본 {i['기본 처리']}")
            for fl in i['확인']:
                print(f'     · {fl}')
            if i['참고']:
                print(f"     · {i['참고']}")
            for cd in i['후보']:
                print(f"     후보 {cd['번호']}: {to_date(cd['일자']).month}/{to_date(cd['일자']).day} 주문 {cd['판매처']} {pretty(cd['상품명'])} {cd['수량']}개 (주문번호 {cd['주문번호']}, {cd['금액']:,}원)")
            if i['후보 수'] > 10:
                print(f"     … 후보 {i['후보 수'] - 10}건 더 (주문일·주문번호로 좁혀주세요)")
    if c['existing']:
        print('== 이미 원장에 있음 (건너뜀) ==')
        for i in items:
            if i['상태 구분'] == 'existing':
                print(line(i).replace('처리하겠습니다.', '— 이미 기록돼 있어 건너뜁니다.'))


def apply(a):
    review = json.loads(Path(a.review).read_text(encoding='utf-8'))
    ledger = Path(review['원장'])
    guard(ledger, review['원장 해시'])
    dec = json.loads(Path(a.decisions).read_text(encoding='utf-8')).get('결정', {}) if a.decisions else {}
    basis = review.get('일자 기준', '주문일')
    rows = {'반품': [], '취소': []}
    held, skipped = [], []
    for it in review['items']:
        d = dec.get(str(it['id']), {})
        act = d.get('처리') or it['기본 처리']
        if it['상태 구분'] == 'existing' and not d:
            continue
        if act == 'skip':
            skipped.append(it)
            continue
        if act == 'hold':
            held.append(it)
            continue
        it = dict(it)
        if d.get('후보'):
            cd = next((x for x in it['후보'] if x['번호'] == int(d['후보'])), None)
            if not cd:
                print(f"[{it['id']}] 후보 {d['후보']}번이 없어 보류합니다.")
                held.append(it)
                continue
            qty = it['수량'] or cd['수량']
            it.update({'판매처': cd['판매처'], '주문번호': cd['주문번호'], '상품명': cd['상품명'], '수량': qty,
                       '금액': int(round(cd['금액'] * qty / cd['수량'])) if cd['수량'] else cd['금액'], '주문일': cd['일자']})
            it['일자'] = cd['일자'] if basis == '주문일' else it['일자']
        for k in ('구분', '상품명', '수량', '금액', '일자'):
            if d.get(k) not in (None, ''):
                it[k] = d[k]
        date = to_date(it['일자'])
        if it['구분'] not in SHEET or date is None or it['금액'] is None or not it['수량'] or not it['판매처']:
            print(f"[{it['id']}] 구분·일자·금액·수량·판매처 중 빠진 값이 있어 보류합니다.")
            held.append(it)
            continue
        rows[it['구분']].append({'일자': date, '년월': date.strftime('%Y-%m'), '주차': week_label(date), '판매처': it['판매처'],
                                 '주문번호': it['주문번호'], '상품명': it['상품명'], '수량': int(it['수량']), '금액': int(it['금액']),
                                 '출처': it['출처'], '등록일시': now_str()})
    def save_pending():
        pf = Path(review.get('보류 파일') or pending_path(ledger))
        keep = [it['원본'] for it in held if it.get('원본')]
        if keep:
            pf.write_text(json.dumps(keep, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        elif pf.exists():
            pf.write_text('[]', encoding='utf-8')
        return len(keep)

    if not (rows['반품'] or rows['취소']):
        n = save_pending()
        print('원장에 넣을 반품·취소가 없습니다. 원장은 바꾸지 않았습니다.')
        print(f'넣지 않음 {len(skipped)}줄, 보류 {len(held)}줄 (보류는 다음 반품·취소 반영이나 발주서 정리 뒤에 다시 확인: {n}줄 저장)')
        return
    bk = backup(ledger)
    wb = openpyxl.load_workbook(ledger)
    append_rows(wb, '반품', rows['반품'])
    append_rows(wb, '취소', rows['취소'])
    srcs = sorted({f['파일'] for f in review['파일']})
    flagged = sum(1 for it in review['items'] if it['상태 구분'] == 'flag')
    append_rows(wb, '업로드기록', [{'일시': now_str(), '작업': '반품·취소 반영', '파일': ', '.join(srcs), '매출': 0, '반품': len(rows['반품']),
                                  '취소': len(rows['취소']), '확인 필요': flagged, '제외': len(skipped),
                                  '메모': (f'보류 {len(held)}건 · ' if held else '') + f'일자 기준 {basis} · 백업 {bk.name}'}])
    wb.save(ledger)
    print(f'원장에 반영했습니다: {ledger}')
    print(f'백업: {bk}')
    for k in ('반품', '취소'):
        print(f"{k} +{len(rows[k])}줄 ({sum(r['금액'] for r in rows[k]):,}원)")
        for r in rows[k]:
            print(f"   {r['일자']} {r['판매처']} {r['주문번호']} {r['상품명']} ×{r['수량']} {r['금액']:,}원")
    n = save_pending()
    print(f'넣지 않음 {len(skipped)}줄, 보류 {len(held)}줄' + (f' (보류 {n}줄은 저장해 두고 다음에 다시 확인)' if n else ''))
    for it in held:
        print(f"보류 [{it['id']}] {it['구분']} {it['판매처']} {it['주문번호']} {it['상품명']}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('plan')
    p.add_argument('--ledger', required=True)
    p.add_argument('--files', nargs='*')
    p.add_argument('--items')
    p.add_argument('--out', required=True)
    p.add_argument('--file-kind', action='append')
    p.add_argument('--file-channel', action='append')
    q = sub.add_parser('apply')
    q.add_argument('--review', required=True)
    q.add_argument('--decisions')
    a = ap.parse_args()
    if a.cmd == 'plan':
        if not a.files and not a.items and not pending_path(a.ledger).exists():
            ap.error('--files 또는 --items 중 하나는 있어야 합니다 (지난 보류도 없음)')
        plan(a)
    else:
        apply(a)


if __name__ == '__main__':
    main()
