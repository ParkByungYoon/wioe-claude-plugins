"""대시보드 '입력' 탭에서 저장한 월 목표·입고·협찬을 원장으로 옮겨 적는다. 반영 전 원장을 백업한다.

사용: python sync_inputs.py --ledger <원장.xlsx> --inputs inputs.json
inputs.json: {"targets": [...], "stock": [...], "sponsor": [...]}  — 대시보드 저장소의 행(각 행에 id)
이미 옮긴 행(원장반영 표시가 있거나, 원장 출처 칸에 같은 id가 있는 행)은 건너뛴다.
출력(JSON): 이번에 옮긴 id 목록 → 대시보드에서 그 행들에 '원장반영' 표시를 남긴다.
"""
import argparse
import json
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import append_rows, backup, clean, ledger_frames, now_str, to_date  # noqa: E402


def num(v):
    try:
        return None if v in (None, '') else float(v)
    except (TypeError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--inputs', required=True)
    a = ap.parse_args()
    data = json.loads(Path(a.inputs).read_text(encoding='utf-8'))
    L = ledger_frames(a.ledger)
    done = set()
    for name in ('월목표', '입고', '협찬'):
        for s in L[name]['출처'].map(clean):
            if s.startswith('대시보드 입력 (') and s.endswith(')'):
                done.add(s[len('대시보드 입력 ('):-1])
    known_products = {clean(x): i for i, x in enumerate(L['상품']['상품명'])}

    tg, st, sp, newp, applied = [], [], [], [], {'targets': [], 'stock': [], 'sponsor': []}
    for r in data.get('targets', []):
        if r.get('원장반영') or r['id'] in done or not r.get('년월') or not r.get('목표그룹'):
            continue
        fee = num(r.get('수수료율'))
        tg.append({'년월': clean(r['년월'])[:7], '목표그룹': clean(r['목표그룹']), '목표': int(num(r.get('목표')) or 0), '수수료율': fee,
                   '정산주기': clean(r.get('정산주기')), 'MD PLAN 실적': None, '출처': f"대시보드 입력 ({r['id']})", '등록일시': clean(r.get('입력시각'))[:16].replace('T', ' ') or now_str()})
        applied['targets'].append(r['id'])
    for r in data.get('stock', []):
        if r.get('원장반영') or r['id'] in done or not r.get('상품명'):
            continue
        name = clean(r['상품명'])
        st.append({'입고일': to_date(r.get('입고일')), '시즌': clean(r.get('시즌')), '상품명': name, '차수': clean(r.get('차수')), '수량': int(num(r.get('수량')) or 0),
                   '출처': f"대시보드 입력 ({r['id']})", '등록일시': clean(r.get('입력시각'))[:16].replace('T', ' ') or now_str()})
        if name not in known_products and (num(r.get('판매가')) or num(r.get('원가'))):
            newp.append({'상품명': name, '시즌': clean(r.get('시즌')), '판매가': num(r.get('판매가')), '원가': num(r.get('원가')), '비고': f"대시보드 입고 입력에서 추가 ({r['id']})"})
            known_products[name] = -1
        applied['stock'].append(r['id'])
    for r in data.get('sponsor', []):
        if r.get('원장반영') or r['id'] in done or not r.get('상품명'):
            continue
        sp.append({'일자': to_date(r.get('일자')), '시즌': '', '상품명': clean(r['상품명']), '수량': int(num(r.get('수량')) or 0), '메모': clean(r.get('메모')),
                   '출처': f"대시보드 입력 ({r['id']})", '등록일시': clean(r.get('입력시각'))[:16].replace('T', ' ') or now_str()})
        applied['sponsor'].append(r['id'])

    if tg or st or sp:
        bk = backup(a.ledger)
        wb = openpyxl.load_workbook(a.ledger)
        append_rows(wb, '월목표', tg)
        append_rows(wb, '입고', st)
        append_rows(wb, '협찬', sp)
        append_rows(wb, '상품', newp)
        append_rows(wb, '업로드기록', [{'일시': now_str(), '작업': '대시보드 입력 반영', '파일': '대시보드 입력 탭', '매출': 0, '반품': 0, '취소': 0, '확인 필요': 0, '제외': 0,
                                      '메모': f'월목표 {len(tg)} · 입고 {len(st)} · 협찬 {len(sp)} · 새 상품 {len(newp)}'}])
        wb.save(a.ledger)
        applied['백업'] = str(bk)
    applied['요약'] = f'월목표 {len(tg)}줄, 입고 {len(st)}줄, 협찬 {len(sp)}줄, 새 상품 {len(newp)}개를 원장에 옮김' if (tg or st or sp) else '옮길 입력이 없음'
    print(json.dumps(applied, ensure_ascii=False))


if __name__ == '__main__':
    main()
