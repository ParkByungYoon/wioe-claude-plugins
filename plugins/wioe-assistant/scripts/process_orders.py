"""발주서·주문 파일을 읽어 원장과 대조하고 '확인 목록'(review.json)을 만든다. 원장은 바꾸지 않는다.

사용: python process_orders.py --ledger <원장.xlsx> --files <파일1> [<파일2> ...] --out review.json

읽는 파일 형식 (첫 행 열 이름으로 자동 판별):
  대행사 통합 발주서  : 쇼핑몰, 주문번호(쇼핑몰), 주문일자, 상품명, 옵션(수집), 수량, 판매가, 총금액, 클레임구분, 주문상태
  W컨셉 주문내역      : 결제일시, 주문번호, 주문상태, 상품명, 옵션1, 수량, 금액, 고객결제금액
  29CM 주문상품 내역  : 주문번호, 주문상태, 상품명, 옵션, 판매가, 수량, 판매액, 실 판매액, 주문일시
  ZVZO 주문 목록      : 주문코드, 주문상품번호, 주문일, 상품명, 옵션명, 수량, 판매 금액, 주문 상태
개인정보 열(주문자·수취인·전화·주소·배송메시지 등)은 읽지 않는다.

같은 주문 판정: (판매처, 주문번호, 상품명)이 같으면 같은 주문 줄. 같은 주문에 같은 상품이 여러 줄이면 줄 수로 비교.
날짜는 판정에 쓰지 않는다(파일마다 주문일·결제일 기준이 달라 하루씩 어긋나는 일이 있음).
"""
import argparse
import datetime as dt
import difflib
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import warnings

import pandas as pd

warnings.filterwarnings('ignore', category=UserWarning, module='openpyxl')

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import EXIT_LOCKED, LOCKED_MSG, SIZES, clean, excel_open, ledger_frames, order_key, read_settings, to_date, to_num  # noqa: E402

STOP_WORDS = ('취소', '환불', '반품')
WARN_WORDS = ('교환',)

FORMATS = {
    'agency': {'need': {'쇼핑몰', '주문번호(쇼핑몰)', '상품명', '수량'}, 'label': '대행사 통합 발주서'},
    'wconcept': {'need': {'결제일시', '주문번호', '고객결제금액'}, 'label': 'W컨셉 주문내역', 'channel_key': '[W컨셉 주문내역 파일]'},
    '29cm': {'need': {'실 판매액', '주문일시', '주문번호'}, 'label': '29CM 주문상품 내역', 'channel_key': '[29CM 주문상품 내역 파일]'},
    'zvzo': {'need': {'주문코드', '주문상품번호', '판매 금액'}, 'label': 'ZVZO 주문 목록', 'channel_key': '[ZVZO 주문 목록 파일]'},
}


def detect(cols):
    cols = set(cols)
    for k, f in FORMATS.items():
        if f['need'] <= cols:
            return k
    return None


def parse_size(opt):
    s = clean(opt)
    if ']' in s:
        s = s[s.find(']') + 1:]
    s = s.replace(':', '/').replace('_', '/')
    return s.split('/')[-1].strip()


def raw_no(v):
    """주문번호 원문과, 엑셀이 숫자로 저장해 끝자리가 뭉개졌을 가능성."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = str(int(v)) if float(v).is_integer() else str(v)
        return s, len(s) > 15
    return clean(v), False


def amount_of(row, col, qty):
    if not col:
        return None
    v = row.get(col)
    try:
        v = float(str(v).replace(',', ''))
    except (TypeError, ValueError):
        return None
    if col == '판매가':  # 대행사 발주서의 판매가는 1개 가격
        v = v * qty
    return int(round(v))


def read_file(path, settings):
    df = pd.read_excel(path, dtype=object)
    fmt = detect(df.columns)
    if fmt is None:
        return None, [], f'형식을 알 수 없는 파일 (첫 행 열: {", ".join(map(str, list(df.columns)[:8]))} …)'
    rows = []
    for i, r in enumerate(df.to_dict('records'), start=2):
        if fmt == 'agency':
            shop = clean(r.get('쇼핑몰'))
            ch = settings['channels'].get(shop)
            no, numeric = raw_no(r.get('주문번호(쇼핑몰)'))
            name, opt, qty = clean(r.get('상품명')), r.get('옵션(수집)'), r.get('수량')
            date = to_date(r.get('주문일자')) or to_date(r.get('날짜'))
            status = ' '.join(x for x in [clean(r.get('클레임구분')), clean(r.get('클레임내용')), clean(r.get('주문상태'))] if x)
            src_ch = shop
        else:
            key = FORMATS[fmt]['channel_key']
            ch = settings['channels'].get(key)
            src_ch = key
            if fmt == 'wconcept':
                no, numeric = raw_no(r.get('주문번호'))
                name, opt, qty = clean(r.get('상품명')), r.get('옵션1'), r.get('수량')
                date, status = to_date(r.get('결제일시')), clean(r.get('주문상태'))
            elif fmt == '29cm':
                no, numeric = raw_no(r.get('주문번호'))
                name, opt, qty = clean(r.get('상품명')), r.get('옵션'), r.get('수량')
                date, status = to_date(r.get('주문일시')), clean(r.get('주문상태'))
            else:  # zvzo
                no, numeric = raw_no(r.get('주문코드'))
                name, opt, qty = clean(r.get('상품명')), r.get('옵션명'), r.get('수량')
                date, status = to_date(r.get('주문일')), clean(r.get('주문 상태'))
        if not name and not no:
            continue
        try:
            qty = int(float(qty))
        except (TypeError, ValueError):
            qty = None
        base = settings['alias'].get(name, name)
        size_raw = parse_size(opt)
        size = settings['sizes'].get(size_raw.upper(), size_raw.upper() if size_raw.upper() in SIZES else size_raw)
        product = f'{base}_{size}' if size else base
        rows.append({'파일': Path(path).name, '행': i, '형식': FORMATS[fmt]['label'], '원본 판매처': src_ch,
                     '판매처': ch['std'] if ch else '', '일자': date.isoformat() if date else '', '주문번호': no, '주문번호숫자': numeric,
                     '상품명': product, '원본 상품명': name, '원본 옵션': clean(opt), '사이즈': size, '수량': qty,
                     '금액': amount_of(r, ch['amount'], qty or 0) if ch else None, '금액 열': ch['amount'] if ch else '', '상태': status})
    return fmt, rows, None


def file_hash(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--files', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if excel_open(a.ledger):
        print(LOCKED_MSG)
        sys.exit(EXIT_LOCKED)
    settings = read_settings(a.ledger)
    L = ledger_frames(a.ledger)
    sales = L['매출']

    known = set(L['상품']['상품명'].map(clean)) | set(L['입고']['상품명'].map(clean)) | set(sales['상품명'])
    known.discard('')
    led_count = Counter((r.판매처, order_key(r.주문번호), r.상품명) for r in sales.itertuples())
    led_orders = defaultdict(list)
    for r in sales.itertuples():
        led_orders[(r.판매처, order_key(r.주문번호))].append({'일자': r.일자.isoformat(), '상품명': r.상품명, '금액': int(r.금액)})
    excluded = Counter((clean(r.판매처), order_key(r.주문번호), clean(r.상품명)) for r in L['제외기록'].itertuples())
    canc_keys = {(r.판매처, order_key(r.주문번호), r.상품명) for r in pd.concat([L['취소'], L['반품']]).itertuples()}

    files, all_rows, errors = [], [], []
    for f in a.files:
        fmt, rows, err = read_file(f, settings)
        files.append({'파일': Path(f).name, '형식': FORMATS[fmt]['label'] if fmt else '알 수 없음', '행 수': len(rows)})
        if err:
            errors.append({'파일': Path(f).name, '문제': err})
        all_rows.extend(rows)

    # 같은 주문이 여러 파일에 있으면(예: 발주서와 W컨셉 파일) 파일별 줄 수 중 가장 큰 값만큼만 센다
    per_file = defaultdict(Counter)
    for r in all_rows:
        per_file[r['파일']][(r['판매처'], order_key(r['주문번호']), r['상품명'])] += 1
    # 한 파일이라도 취소·환불 상태면 같은 주문 줄 전체에 그 상태를 적용 (발주서는 발주 시점 상태라 늦게 바뀐 상태를 모름)
    status_by_key = defaultdict(set)
    for r in all_rows:
        if r['상태']:
            status_by_key[(r['판매처'], order_key(r['주문번호']), r['상품명'])].add(f"{r['상태']} ({r['형식']})")
    for r in all_rows:
        sts = status_by_key.get((r['판매처'], order_key(r['주문번호']), r['상품명']), set())
        stop_sts = [x for x in sts if any(w in x for w in STOP_WORDS)]
        if stop_sts and not any(w in r['상태'] for w in STOP_WORDS):
            r['상태'] = (r['상태'] + ' / ' if r['상태'] else '') + ', '.join(sorted(stop_sts))
    seen = Counter()
    items = []
    for r in all_rows:
        key = (r['판매처'], order_key(r['주문번호']), r['상품명'])
        seen[(r['파일'], key)] += 1
        occ = seen[(r['파일'], key)]
        flags, default, sugg = [], 'add', []
        stop = any(w in r['상태'] for w in STOP_WORDS)
        existing = occ <= led_count.get(key, 0)
        was_excluded = not existing and occ <= led_count.get(key, 0) + excluded.get(key, 0)
        order = [x['파일'] for x in files]
        earlier = order[:order.index(r['파일'])]
        dup_other_file = occ <= max([per_file[f][key] for f in earlier] or [0])
        if existing:
            kind = 'existing'
            default = 'skip'
            if stop and key not in canc_keys:
                kind = 'flag'
                flags.append(f'이미 기록된 주문인데 지금 상태가 "{r["상태"]}" — 취소·반품 기록 추가 여부 확인')
        elif was_excluded:
            kind, default = 'excluded', 'skip'
        elif dup_other_file:
            kind, default = 'existing', 'skip'
            flags.append('같은 주문이 함께 올린 다른 파일에도 있음 (한 번만 셈)')
        else:
            kind = 'new'
            if not r['판매처']:
                flags.append(f'설정에 없는 판매처 "{r["원본 판매처"]}" — 설정_판매처에 추가 필요')
                default = 'hold'
            if stop:
                flags.append(f'주문 상태가 "{r["상태"]}"')
                default = 'skip'
            elif any(w in r['상태'] for w in WARN_WORDS):
                flags.append(f'주문 상태가 "{r["상태"]}"')
            if not r['일자']:
                flags.append('주문일을 읽지 못함')
                default = 'hold'
            if r['금액'] is None or r['수량'] is None:
                flags.append('금액 또는 수량을 읽지 못함')
                default = 'hold'
            elif r['금액'] <= 0:
                flags.append('금액이 0원 이하')
            if r['주문번호숫자']:
                flags.append('주문번호가 숫자로 저장돼 끝자리가 바뀌었을 수 있음 (앞 13자리로 비교)')
            if not r['주문번호']:
                flags.append('주문번호 없음')
            if r['상품명'] not in known:
                base = r['상품명'].rsplit('_', 1)[0]
                sugg = difflib.get_close_matches(r['상품명'], sorted(known), n=3, cutoff=0.75)
                same_base = sorted(k for k in known if k.rsplit('_', 1)[0] == base)
                if same_base:
                    flags.append(f'처음 보는 사이즈 (같은 상품의 기존 표기: {", ".join(same_base[:4])})')
                else:
                    flags.append('처음 보는 상품명')
                sugg = (same_base[:3] or sugg)
                if default == 'add':
                    default = 'hold'
            if r['사이즈'] and r['사이즈'].upper() not in SIZES:
                flags.append(f'사이즈 표기 "{r["사이즈"]}" 확인')
            other = [x for x in led_orders.get((r['판매처'], order_key(r['주문번호'])), []) if x['상품명'] != r['상품명']]
            if r['주문번호'] and other:
                flags.append('같은 주문번호가 원장에 다른 상품으로 있음: ' + '; '.join(f'{x["일자"]} {x["상품명"]} {x["금액"]:,}원' for x in other[:3]))
                if default == 'add':
                    default = 'hold'
            if r['판매처'] == '지그재그' and default == 'add':
                flags.append('지그재그: 쿠폰 사용 건이면 실결제액으로 금액 수정 필요 (발주서에 쿠폰 금액 없음)')
            if flags:
                kind = 'flag'
        led = [x for x in led_orders.get((r['판매처'], order_key(r['주문번호'])), []) if x['상품명'] == r['상품명']] if existing else []
        items.append({**r, 'id': len(items) + 1, '구분': kind, '확인': flags, '기본 처리': default, '추천 상품명': sugg,
                      '원장 일자': led[0]['일자'] if led else '', '원장 금액': led[0]['금액'] if led else None})

    c = Counter(i['구분'] for i in items)
    d = Counter(i['기본 처리'] for i in items if i['구분'] not in ('existing', 'excluded'))
    review = {'만든 시각': dt.datetime.now().isoformat(timespec='seconds'), '원장': str(a.ledger), '원장 해시': file_hash(a.ledger),
              '반품·취소 일자 기준': clean(settings['other'].get('반품·취소 일자 기준')) or '주문일', '파일': files, '읽지 못한 파일': errors, 'items': items,
              '요약': {'전체 줄': len(items), '이미 원장에 있음': c['existing'], '전에 제외한 줄': c['excluded'], '새 주문(문제 없음)': c['new'], '확인 필요': c['flag'],
                     '기본: 추가': d['add'], '기본: 제외': d['skip'], '기본: 보류': d['hold'],
                     '추가될 금액(기본)': sum(i['금액'] or 0 for i in items if i['구분'] not in ('existing', 'excluded') and i['기본 처리'] == 'add')}}
    Path(a.out).write_text(json.dumps(review, ensure_ascii=False, indent=1, default=str), encoding='utf-8')

    print('== 파일 ==')
    for f in files:
        print(f"- {f['파일']}: {f['형식']}, {f['행 수']}줄")
    for e in errors:
        print(f"- 읽지 못함: {e['파일']} — {e['문제']}")
    print('== 요약 ==')
    for k, v in review['요약'].items():
        print(f'- {k}: {v:,}' if isinstance(v, int) else f'- {k}: {v}')
    print('== 새 주문 (문제 없음) ==')
    for i in items:
        if i['구분'] == 'new':
            print(f"[{i['id']}] {i['일자']} {i['판매처']} {i['주문번호']} {i['상품명']} ×{i['수량']} {i['금액']:,}원")
    print('== 확인 필요 ==')
    for i in items:
        if i['구분'] == 'flag':
            amt = f"{i['금액']:,}원" if isinstance(i['금액'], int) else '금액?'
            print(f"[{i['id']}] {i['일자']} {i['판매처'] or i['원본 판매처']} {i['주문번호']} {i['상품명']} ×{i['수량']} {amt} → 기본 {i['기본 처리']}")
            for fl in i['확인']:
                print(f'     · {fl}')
            if i['추천 상품명']:
                print(f"     · 추천 상품명: {', '.join(i['추천 상품명'])}")


if __name__ == '__main__':
    main()
