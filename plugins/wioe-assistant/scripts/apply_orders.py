"""확인 목록(review.json)과 결정을 받아 원장에 반영한다. 반영 전 원장을 백업한다.

사용: python apply_orders.py --review review.json [--decisions decisions.json]
decisions.json 예:
{
  "결정": {
    "61":  {"처리": "skip"},
    "130": {"처리": "add", "금액": 69500},
    "275": {"처리": "add", "상품명": "Cable Wool Collar Cardigan_Oatmeal_FREE", "별칭 저장": true},
    "52":  {"처리": "cancel", "일자": "2026-11-24"}
  }
}
처리: add(매출 추가) / skip(넣지 않음, 제외기록에 남겨 다음부터 조용히 건너뜀) / hold(보류, 다음에도 다시 물음) / cancel(취소 기록 추가) / return(반품 기록 추가)
  취소·반품의 금액은 원장 매출의 원래 줄 금액, 일자는 설정_기타 '반품·취소 일자 기준'(기본 주문일)을 따른다.
결정이 없는 줄은 확인 목록의 '기본 처리'를 따른다. 이미 원장에 있는 줄은 cancel/return 결정이 있을 때만 바뀐다.
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import append_rows, backup, guard, now_str, to_date, week_label  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--review', required=True)
    ap.add_argument('--decisions')
    a = ap.parse_args()
    review = json.loads(Path(a.review).read_text(encoding='utf-8'))
    ledger = Path(review['원장'])
    guard(ledger, review['원장 해시'])  # 엑셀에서 열려 있거나 확인 목록 뒤에 바뀌었으면 멈춤 → process_orders.py부터 다시
    dec = json.loads(Path(a.decisions).read_text(encoding='utf-8')).get('결정', {}) if a.decisions else {}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()

    add, canc, ret, alias, held, skipped = [], [], [], [], [], []
    for it in review['items']:
        d = dec.get(str(it['id']), {})
        act = d.get('처리') or ('skip' if it['구분'] == 'existing' else it['기본 처리'])
        if it['구분'] in ('existing', 'excluded') and act not in ('cancel', 'return'):
            continue
        if act in ('skip',):
            skipped.append(it)
            continue
        if act == 'hold':
            held.append(it)
            continue
        name = d.get('상품명') or it['상품명']
        claim = act in ('cancel', 'return')
        # 취소·반품은 원장 매출의 원래 줄과 같은 금액, 일자는 설정(기본: 원래 주문일 — 기존 수기 기록과 같음)
        amount = d.get('금액', it.get('원장 금액') if claim and it.get('원장 금액') is not None else it['금액'])
        qty = d.get('수량', it['수량'])
        if d.get('일자'):
            date = to_date(d.get('일자'))
        elif claim:
            date = today if review.get('반품·취소 일자 기준') == '처리일' else (to_date(it.get('원장 일자')) or to_date(it['일자']))
        else:
            date = to_date(it['일자'])
        if date is None or amount is None or qty is None or not it['판매처']:
            held.append(it)
            continue
        row = {'일자': date, '년월': date.strftime('%Y-%m'), '주차': week_label(date), '판매처': it['판매처'], '주문번호': it['주문번호'],
               '상품명': name, '수량': int(qty), '금액': int(amount), '출처': it['파일'], '등록일시': now_str()}
        {'add': add, 'cancel': canc, 'return': ret}[act].append(row)
        if d.get('별칭 저장') and d.get('상품명'):
            src_base = it['원본 상품명']
            dst_base = d['상품명'].rsplit('_', 1)[0]
            if src_base and src_base != dst_base:
                alias.append({'파일 상품명 (사이즈 제외)': src_base, '정식 상품명 (사이즈 제외)': dst_base})

    if not (add or canc or ret or alias or skipped):
        print('원장에 추가할 줄이 없습니다. 원장은 바꾸지 않았습니다.')
        print(json.dumps({'추가': 0, '보류': len(held), '제외': len(skipped)}, ensure_ascii=False))
        return
    bk = backup(ledger)
    wb = openpyxl.load_workbook(ledger)
    append_rows(wb, '매출', add)
    append_rows(wb, '취소', canc)
    append_rows(wb, '반품', ret)
    append_rows(wb, '제외기록', [{'일시': now_str(), '판매처': it['판매처'] or it['원본 판매처'], '주문번호': it['주문번호'], '상품명': it['상품명'],
                                 '사유': '; '.join(it['확인']) or '제외 선택'} for it in skipped])
    if alias:
        append_rows(wb, '설정_별칭', alias)
    flagged = sum(1 for it in review['items'] if it['구분'] == 'flag')
    files = ', '.join(f['파일'] for f in review['파일'])
    append_rows(wb, '업로드기록', [{'일시': now_str(), '작업': '발주서 정리', '파일': files, '매출': len(add), '반품': len(ret), '취소': len(canc),
                                  '확인 필요': flagged, '제외': len(skipped), '메모': (f'보류 {len(held)}건 · ' if held else '') + f'백업 {bk.name}'}])
    wb.save(ledger)
    print(f'원장에 반영했습니다: {ledger}')
    print(f'백업: {bk}')
    print(f'매출 +{len(add)}줄 ({sum(r["금액"] for r in add):,}원), 취소 +{len(canc)}줄, 반품 +{len(ret)}줄, 별칭 +{len(alias)}줄, 제외 {len(skipped)}줄, 보류 {len(held)}줄')
    for it in held:
        print(f"보류 [{it['id']}] {it['일자']} {it['판매처'] or it['원본 판매처']} {it['주문번호']} {it['상품명']}")


if __name__ == '__main__':
    main()
