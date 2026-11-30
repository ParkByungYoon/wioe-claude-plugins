"""원장 고치기: 대화로 받은 변경을 미리보기로 보여주고, 확인 후 반영한다.

1) 미리보기 (원장은 바뀌지 않음)
   python edit_ledger.py plan --ledger <원장.xlsx> --ops ops.json --out plan.json
2) 반영 (확인 받은 뒤)
   python edit_ledger.py apply --plan plan.json

ops.json = {"ops": [ {...}, ... ]}  — 한 번에 여러 개 가능. 종류:
  {"type":"add_target",  "년월":"2026-12", "목표그룹":"w컨셉", "목표":30000000, "수수료율":30, "정산주기":"익월 10일"}
        같은 달·판매처 목표가 있으면 그 줄을 고친다(수수료율·정산주기는 준 것만). 수수료율은 30 또는 0.3 모두 가능.
  {"type":"add_stock",   "입고일":"2026-11-30", "상품명":"…_FREE", "수량":10, "차수":"2차", "시즌":"26 Winter"}
  {"type":"add_sponsor", "일자":"2026-11-30", "상품명":"…_FREE", "수량":1, "메모":"촬영"}
  {"type":"add_sale",    "일자":"2026-11-30", "판매처":"자사몰", "주문번호":"…", "상품명":"…_FREE", "수량":1, "금액":59000}
  {"type":"set_product", "상품명":"…_FREE", "판매가":159000, "원가":48000, "시즌":"26 Winter"}   (있으면 고치고 없으면 추가)
  {"type":"rename_product", "from":"…_m", "to":"…_M"}   매출·반품·취소·입고·협찬·상품·제외기록의 같은 이름을 모두 바꿈
  {"type":"set_channel", "파일 표기":"…", "표준 판매처":"…", "목표그룹":"…", "금액 열":"…", "비고":"…"}
  {"type":"set_alias",   "파일 상품명":"…", "정식 상품명":"…"}
  {"type":"set_size",    "파일 표기":"…", "표준 사이즈":"…"}
  {"type":"set_other",   "항목":"재고 부족 기준", "값":5}

미리보기는 바뀌는 줄(전→후)과 추가되는 줄, 재고·매출에 미치는 영향을 보여준다.
반영할 때 원장이 엑셀에서 열려 있거나 미리보기 뒤에 바뀌었으면 멈춘다.
"""
import argparse
import copy
import datetime as dt
import difflib
import json
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import (SHEETS, SIZES, EXIT_LOCKED, LOCKED_MSG, append_rows, backup, clean, excel_open, file_hash, guard,  # noqa: E402
                         ledger_frames, now_str, order_key, read_settings, stock_table, to_date, to_num, week_label)

SRC = '대화 입력'


class Plan:
    def __init__(self, wb):
        self.wb = wb
        self.changes = []   # {op, sheet, kind, row, before, after}
        self.notes = []     # 확인 필요·알림
        self.errors = []
        self.products = set()
        self.sales_touch = []

    def cols(self, sheet):
        return SHEETS[sheet]

    def rows(self, sheet):
        ws = self.wb[sheet]
        cols = self.cols(sheet)
        for r in range(2, ws.max_row + 1):
            vals = {c: ws.cell(r, i + 1).value for i, c in enumerate(cols)}
            if any(v not in (None, '') for v in vals.values()):
                yield r, vals

    def add(self, i, sheet, row):
        r = append_rows(self.wb, sheet, [row])
        self.changes.append({'op': i, 'sheet': sheet, 'kind': '추가', 'row': r, 'before': None, 'after': show(row, sheet)})

    def update(self, i, sheet, r, new):
        ws = self.wb[sheet]
        cols = self.cols(sheet)
        before = {c: ws.cell(r, k + 1).value for k, c in enumerate(cols)}
        after = dict(before)
        changed = False
        for c, v in new.items():
            if v is None:
                continue
            if before.get(c) != v:
                after[c] = v
                ws.cell(r, cols.index(c) + 1, v)
                changed = True
        if changed:
            self.changes.append({'op': i, 'sheet': sheet, 'kind': '바뀜', 'row': r, 'before': show(before, sheet), 'after': show(after, sheet)})
        return changed


def show(row, sheet):
    out = {}
    for c in SHEETS[sheet]:
        v = row.get(c)
        if isinstance(v, (dt.date, dt.datetime)):
            v = v.strftime('%Y-%m-%d')
        if v not in (None, ''):
            out[c] = v
    return out


def need(op, *keys):
    miss = [k for k in keys if op.get(k) in (None, '')]
    return f'빠진 값: {", ".join(miss)}' if miss else None


def fee_val(v):
    f = to_num(v)
    if f is None:
        return None
    return round(f / 100, 4) if f > 1 else f


def run_ops(wb, ops, settings, L):
    p = Plan(wb)
    known_products = set(L['상품']['상품명'].map(clean)) | set(L['입고']['상품명'].map(clean)) | set(L['매출']['상품명'])
    known_products.discard('')
    std_names = {v['std'] for v in settings['channels'].values() if v['std']}
    groups = {v['group'] for v in settings['channels'].values() if v['group']} | set(L['월목표']['목표그룹'].map(clean))
    product_season = {clean(r.상품명): clean(r.시즌) for r in L['상품'].itertuples()}

    def product_check(i, name):
        if name not in known_products:
            sugg = difflib.get_close_matches(name, sorted(known_products), n=3, cutoff=0.75)
            p.notes.append(f'[{i}] 처음 보는 상품명 "{name}"' + (f' — 비슷한 이름: {", ".join(sugg)}' if sugg else ' — 새 상품이면 판매가·원가도 함께 넣어주세요 (set_product)'))
        p.products.add(name)

    for i, op in enumerate(ops, 1):
        t = op.get('type')
        if t == 'add_target':
            e = need(op, '년월', '목표그룹', '목표')
            ym = clean(op.get('년월'))[:7]
            if e or not re.fullmatch(r'\d{4}-\d{2}', ym):
                p.errors.append(f'[{i}] 월 목표: {e or "년월은 2026-12 형식"}')
                continue
            g = clean(op['목표그룹'])
            if g not in groups:
                p.notes.append(f'[{i}] 처음 보는 판매처 묶음 "{g}" — 대시보드에서 매출과 연결되려면 설정_판매처의 목표그룹과 같은 이름이어야 해요 (있는 이름: {", ".join(sorted(groups))})')
            new = {'목표': int(to_num(op['목표'])), '수수료율': fee_val(op.get('수수료율')), '정산주기': clean(op.get('정산주기')) or None, '출처': SRC, '등록일시': now_str()}
            hit = [r for r, v in p.rows('월목표') if clean(v['년월'])[:7] == ym and clean(v['목표그룹']) == g]
            if hit:
                p.update(i, '월목표', hit[-1], new)
            else:
                p.add(i, '월목표', {'년월': ym, '목표그룹': g, **new})
        elif t in ('add_stock', 'add_sponsor'):
            dkey = '입고일' if t == 'add_stock' else '일자'
            e = need(op, dkey, '상품명', '수량')
            d = to_date(op.get(dkey))
            q = to_num(op.get('수량'))
            if e or d is None or q is None:
                p.errors.append(f'[{i}] {"입고" if t == "add_stock" else "협찬"}: {e or "날짜·수량 형식 확인"}')
                continue
            name = clean(op['상품명'])
            product_check(i, name)
            season = clean(op.get('시즌')) or product_season.get(name, '')
            if t == 'add_stock':
                p.add(i, '입고', {'입고일': d, '시즌': season, '상품명': name, '차수': clean(op.get('차수')), '수량': int(q), '출처': SRC, '등록일시': now_str()})
            else:
                p.add(i, '협찬', {'일자': d, '시즌': season, '상품명': name, '수량': int(q), '메모': clean(op.get('메모')), '출처': SRC, '등록일시': now_str()})
        elif t == 'add_sale':
            e = need(op, '일자', '판매처', '상품명', '수량', '금액')
            d = to_date(op.get('일자'))
            if e or d is None:
                p.errors.append(f'[{i}] 매출: {e or "일자 형식 확인"}')
                continue
            ch_in = clean(op['판매처'])
            ch = settings['channels'].get(ch_in, {}).get('std') or ch_in
            if ch not in std_names:
                p.notes.append(f'[{i}] 처음 보는 판매처 "{ch}" — 설정_판매처에 추가하면 대시보드 묶음이 정해져요')
            name = clean(op['상품명'])
            no = clean(op.get('주문번호'))
            if no:
                dup = L['매출'][(L['매출']['판매처'] == ch) & (L['매출']['주문번호'].map(order_key) == order_key(no)) & (L['매출']['상품명'] == name)]
                if len(dup):
                    p.errors.append(f'[{i}] 같은 주문이 이미 원장에 있어요: {ch} {no} {name} ({dup.iloc[0]["일자"]}) — 중복으로 넣지 않았어요')
                    continue
            product_check(i, name)
            row = {'일자': d, '년월': d.strftime('%Y-%m'), '주차': week_label(d), '판매처': ch, '주문번호': no, '상품명': name,
                   '수량': int(to_num(op['수량'])), '금액': int(round(to_num(op['금액']))), '출처': SRC, '등록일시': now_str()}
            p.add(i, '매출', row)
            p.sales_touch.append((row['년월'], ch))
        elif t == 'set_product':
            e = need(op, '상품명')
            if e:
                p.errors.append(f'[{i}] 상품 정보: {e}')
                continue
            name = clean(op['상품명'])
            new = {'판매가': to_num(op.get('판매가')), '원가': to_num(op.get('원가')), '시즌': clean(op.get('시즌')) or None}
            new = {k: (int(v) if k == '판매가' and v is not None else v) for k, v in new.items()}
            hit = [r for r, v in p.rows('상품') if clean(v['상품명']) == name]
            if hit:
                if not p.update(i, '상품', hit[-1], new):
                    p.notes.append(f'[{i}] "{name}" 상품 정보가 이미 같아서 바뀌는 게 없어요')
            else:
                p.add(i, '상품', {'상품명': name, **{k: v for k, v in new.items() if v is not None}, '비고': f'{SRC} {now_str()}'})
            p.products.add(name)
        elif t == 'rename_product':
            e = need(op, 'from', 'to')
            if e:
                p.errors.append(f'[{i}] 상품명 바꾸기: {e}')
                continue
            a, b = clean(op['from']), clean(op['to'])
            total = 0
            for sheet in ('매출', '반품', '취소', '입고', '협찬', '제외기록'):
                for r, v in list(p.rows(sheet)):
                    if clean(v['상품명']) == a:
                        p.update(i, sheet, r, {'상품명': b})
                        total += 1
            prod_rows = [r for r, v in p.rows('상품') if clean(v['상품명']) == a]
            if prod_rows:
                if b in set(L['상품']['상품명'].map(clean)):
                    p.notes.append(f'[{i}] 상품 시트에 "{b}"가 이미 있어서 "{a}" 줄은 그대로 둬요 (판매가·원가는 "{b}" 줄 기준)')
                else:
                    for r in prod_rows:
                        p.update(i, '상품', r, {'상품명': b})
                        total += 1
            ba, bb = a.rsplit('_', 1)[0], b.rsplit('_', 1)[0]
            if ba != bb:
                for r, v in list(p.rows('설정_별칭')):
                    if clean(v['정식 상품명 (사이즈 제외)']) == ba:
                        p.update(i, '설정_별칭', r, {'정식 상품명 (사이즈 제외)': bb})
            if total == 0:
                sugg = difflib.get_close_matches(a, sorted(known_products), n=3, cutoff=0.7)
                p.errors.append(f'[{i}] 원장에 "{a}"라는 상품명이 없어요' + (f' — 비슷한 이름: {", ".join(sugg)}' if sugg else ''))
                continue
            if b not in known_products:
                p.notes.append(f'[{i}] 바꿀 이름 "{b}"는 원장에 처음 나오는 이름이에요')
            if b.rsplit('_', 1)[-1].upper() not in SIZES:
                p.notes.append(f'[{i}] "{b}"의 끝이 사이즈 표기(FREE·S·M·L…)가 아니에요')
            p.products |= {a, b}
            p.sales_touch.append(('상품명', a))
        elif t in ('set_channel', 'set_alias', 'set_size', 'set_other'):
            sheet, key_col = {'set_channel': ('설정_판매처', '파일 표기'), 'set_alias': ('설정_별칭', '파일 상품명 (사이즈 제외)'),
                              'set_size': ('설정_사이즈', '파일 표기'), 'set_other': ('설정_기타', '항목')}[t]
            in_key = {'set_channel': '파일 표기', 'set_alias': '파일 상품명', 'set_size': '파일 표기', 'set_other': '항목'}[t]
            mapping = {'set_channel': {'표준 판매처': '표준 판매처', '목표그룹': '목표그룹', '금액 열': '금액 열', '비고': '비고'},
                       'set_alias': {'정식 상품명': '정식 상품명 (사이즈 제외)'}, 'set_size': {'표준 사이즈': '표준 사이즈'},
                       'set_other': {'값': '값', '설명': '설명'}}[t]
            e = need(op, in_key)
            if e:
                p.errors.append(f'[{i}] 설정: {e}')
                continue
            k = clean(op[in_key])
            new = {dst: op.get(src) for src, dst in mapping.items() if op.get(src) not in (None, '')}
            if not new:
                p.errors.append(f'[{i}] 설정 "{k}": 바꿀 값이 없어요')
                continue
            hit = [r for r, v in p.rows(sheet) if clean(v[key_col]) == k]
            if hit:
                if not p.update(i, sheet, hit[-1], new):
                    p.notes.append(f'[{i}] 설정 "{k}"는 이미 같은 값이에요')
            else:
                p.add(i, sheet, {key_col: k, **new})
            if t == 'set_channel' and '금액 열' in new:
                p.notes.append(f'[{i}] 금액 열 변경은 앞으로 정리하는 발주서부터 적용돼요. 이미 원장에 있는 매출 금액은 바뀌지 않아요')
            if t == 'set_channel' and ('목표그룹' in new or '표준 판매처' in new):
                std = new.get('표준 판매처') or settings['channels'].get(k, {}).get('std')
                n = int((L['매출']['판매처'] == std).sum()) if std else 0
                if n:
                    p.notes.append(f'[{i}] 판매처 묶음이 바뀌면 대시보드에서 "{std}" 매출 {n:,}줄(과거 포함)의 묶음도 함께 바뀌어요')
        else:
            p.errors.append(f'[{i}] 알 수 없는 작업 종류 "{t}"')
    return p


def impact(before_path, after_path, plan):
    Lb, La = ledger_frames(before_path), ledger_frames(after_path)
    sb, sa = stock_table(Lb), stock_table(La)
    stock = []
    for name in sorted(plan.products):
        b, a = sb.get(name, {}).get('현재고'), sa.get(name, {}).get('현재고')
        if b != a:
            stock.append({'상품명': name, '전': b, '후': a})
    months = []
    keys = {k for k in plan.sales_touch if k[0] != '상품명'}
    for ym, ch in sorted(keys):
        f = lambda L: int(L['매출'][(L['매출']['년월'] == ym) & (L['매출']['판매처'] == ch)]['금액'].sum())
        months.append({'년월': ym, '판매처': ch, '전': f(Lb), '후': f(La)})
    tot = (int(Lb['매출']['금액'].sum()), int(La['매출']['금액'].sum()))
    return {'재고': stock, '월 매출': months, '매출 합계': {'전': tot[0], '후': tot[1]}}


def fmt(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int) and abs(v) >= 1000:
        return f'{v:,}'
    return str(v)


def print_preview(plan, imp, ops):
    print('== 원장 고치기 미리보기 (아직 반영 안 됨) ==')
    for i, op in enumerate(ops, 1):
        ch = [c for c in plan.changes if c['op'] == i]
        if not ch:
            continue
        cnt = Counter((c['sheet'], c['kind']) for c in ch)
        print(f"[{i}] {op['type']}: " + ', '.join(f'{s} {k} {n}줄' for (s, k), n in cnt.items()))
        for c in ch[:12]:
            if c['kind'] == '추가':
                print(f"   + {c['sheet']} {c['row']}행: " + ', '.join(f'{k} {fmt(v)}' for k, v in c['after'].items() if k not in ('등록일시',)))
            else:
                diff = [f'{k}: {fmt(c["before"].get(k, "—"))} → {fmt(v)}' for k, v in c['after'].items() if c['before'].get(k) != v and k != '등록일시']
                ident = ', '.join(f'{k} {fmt(c["before"][k])}' for k in ('일자', '입고일', '년월', '판매처', '목표그룹', '주문번호', '파일 표기', '항목') if k in c['before'])
                print(f"   ~ {c['sheet']} {c['row']}행 ({ident}): " + '; '.join(diff))
        if len(ch) > 12:
            print(f'   … 외 {len(ch) - 12}줄')
    print('== 영향 ==')
    if imp['재고']:
        for s in imp['재고']:
            print(f"- 재고 {s['상품명']}: {fmt(s['전']) if s['전'] is not None else '없음'} → {fmt(s['후']) if s['후'] is not None else '없음'}")
    for m in imp['월 매출']:
        print(f"- {m['년월']} {m['판매처']} 매출: {fmt(m['전'])}원 → {fmt(m['후'])}원")
    t = imp['매출 합계']
    print(f"- 매출 시트 전체 합계: {fmt(t['전'])}원 → {fmt(t['후'])}원" + (' (변화 없음)' if t['전'] == t['후'] else ''))
    if plan.notes:
        print('== 확인할 점 ==')
        for n in plan.notes:
            print(f'- {n}')


def cmd_plan(a):
    ledger = Path(a.ledger)
    if excel_open(ledger):
        print(LOCKED_MSG)
        sys.exit(EXIT_LOCKED)
    ops = json.loads(Path(a.ops).read_text(encoding='utf-8'))['ops']
    h = file_hash(ledger)
    settings = read_settings(ledger)
    L = ledger_frames(ledger)
    wb = openpyxl.load_workbook(ledger)
    plan = run_ops(wb, ops, settings, L)
    if plan.errors:
        print('== 반영할 수 없는 변경 ==')
        for e in plan.errors:
            print(f'- {e}')
    if not plan.changes:
        print('바뀌는 내용이 없어서 미리보기를 만들지 않았어요. (원장은 그대로)')
        sys.exit(2)
    out = Path(a.out)
    staged = out.with_suffix('.xlsx')
    wb.save(staged)
    imp = impact(ledger, staged, plan)
    print_preview(plan, imp, ops)
    out.write_text(json.dumps({'원장': str(ledger), '원장 해시': h, 'staged': str(staged), 'ops': ops, 'errors': plan.errors,
                               'changes': plan.changes, 'impact': imp, 'notes': plan.notes, '만든 시각': now_str()},
                              ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    if plan.errors:
        print('(위 "반영할 수 없는 변경"은 빼고 나머지만 반영돼요)')


def cmd_apply(a):
    plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
    ledger = Path(plan['원장'])
    guard(ledger, plan['원장 해시'])
    bk = backup(ledger)
    wb = openpyxl.load_workbook(plan['staged'])
    summ = Counter((c['sheet'], c['kind']) for c in plan['changes'])
    memo = ', '.join(f'{s} {k} {n}' for (s, k), n in summ.items())
    append_rows(wb, '업로드기록', [{'일시': now_str(), '작업': '원장 고치기', '파일': '대화', '매출': summ.get(('매출', '추가'), 0), '반품': 0, '취소': 0,
                                  '확인 필요': len(plan['notes']), '제외': len(plan['errors']), '메모': f'{memo} · 백업 {bk.name}'}])
    tmp = ledger.with_name(f'.{ledger.stem}_tmp.xlsx')
    wb.save(tmp)
    shutil.move(str(tmp), str(ledger))
    print(f'원장에 반영했습니다: {ledger}')
    print(f'백업(되돌리기용): {bk}')
    print(f'변경: {memo}')
    t = plan['impact']['매출 합계']
    if t['전'] != t['후']:
        print(f"매출 시트 합계: {t['전']:,}원 → {t['후']:,}원")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p1 = sub.add_parser('plan')
    p1.add_argument('--ledger', required=True)
    p1.add_argument('--ops', required=True)
    p1.add_argument('--out', required=True)
    p2 = sub.add_parser('apply')
    p2.add_argument('--plan', required=True)
    a = ap.parse_args()
    cmd_plan(a) if a.cmd == 'plan' else cmd_apply(a)


if __name__ == '__main__':
    main()
