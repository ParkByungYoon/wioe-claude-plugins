"""되돌리기: 원장을 백업 시점으로 되돌린다. 되돌리기 전 현재 원장도 백업하므로 되돌리기 자체도 다시 되돌릴 수 있다.

1) 백업 목록     python restore_ledger.py list --ledger <원장.xlsx>
2) 미리보기      python restore_ledger.py plan --ledger <원장.xlsx> --backup latest|<백업 파일 이름> --out restore.json
3) 반영          python restore_ledger.py apply --plan restore.json

'latest' = 가장 최근 백업 = 마지막 변경(발주서 정리·원장 고치기·설정 변경·되돌리기) 직전의 원장.
미리보기는 되돌리면 사라지는 작업(업로드기록)과 시트별 줄 수·매출 합계 변화를 보여준다.
"""
import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import EXIT_LOCKED, LOCKED_MSG, append_rows, backup, clean, excel_open, file_hash, guard, ledger_frames, now_str  # noqa: E402

SHEETS_TO_COUNT = ['매출', '반품', '취소', '상품', '입고', '협찬', '월목표', '제외기록', '설정_판매처', '설정_별칭', '설정_사이즈', '설정_기타']


def backups(ledger):
    d = Path(ledger).parent / '원장_백업'
    return sorted(d.glob(f'{Path(ledger).stem}_*.xlsx'), key=lambda p: p.name, reverse=True) if d.exists() else []


def stamp(p):
    import re
    m = re.search(r'_(\d{8})_(\d{6})(?:_\d+)?$', p.stem)  # 같은 초의 두 번째 백업은 끝에 _2
    try:
        return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S').strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError, AttributeError):
        return '?'


def summary(path):
    L = ledger_frames(path)
    counts = {s: len(L[s]) if s in L else None for s in SHEETS_TO_COUNT}
    for s in SHEETS_TO_COUNT:
        if counts[s] is None:
            import pandas as pd
            counts[s] = len(pd.read_excel(path, sheet_name=s).dropna(how='all'))
    logs = [(clean(r.일시), clean(r.작업), clean(r.메모)) for r in L['업로드기록'].itertuples() if clean(r.일시)]
    return {'counts': counts, 'sales_total': int(L['매출']['금액'].sum()), 'logs': logs}


def cmd_list(a):
    bs = backups(a.ledger)
    if not bs:
        print('백업이 없어요.')
        return
    cur = summary(a.ledger)
    print('== 최근 백업 (최신 순) ==')
    for p in bs[:10]:
        made_by = next((f'{t[1]} ({t[0]})' for t in reversed(cur['logs']) if f'백업 {p.name}' in t[2]), '')
        print(f'- {p.name} · {stamp(p)}' + (f' · 이 작업 직전 상태: {made_by}' if made_by else ''))
    if len(bs) > 10:
        print(f'… 외 {len(bs) - 10}개')


def cmd_plan(a):
    ledger = Path(a.ledger)
    if excel_open(ledger):
        print(LOCKED_MSG)
        sys.exit(EXIT_LOCKED)
    bs = backups(ledger)
    if not bs:
        sys.exit('백업이 없어서 되돌릴 수 없어요.')
    target = bs[0] if a.backup == 'latest' else next((p for p in bs if p.name == a.backup), None)
    if target is None:
        sys.exit(f'백업 "{a.backup}"을 찾지 못했어요. list로 이름을 확인하세요.')
    now, then = summary(ledger), summary(target)
    lost = [t for t in now['logs'] if t not in then['logs']]
    print(f'== 되돌리기 미리보기 (아직 반영 안 됨) ==')
    print(f'되돌릴 시점: {target.name} ({stamp(target)})')
    if lost:
        print('되돌리면 사라지는 작업:')
        for t in lost:
            print(f'- {t[0]} {t[1]} — {t[2]}')
    else:
        print('업로드기록상 사라지는 작업은 없어요 (엑셀에서 직접 고친 내용은 기록에 안 남아요).')
    print('시트별 줄 수 (지금 → 되돌린 후):')
    for s in SHEETS_TO_COUNT:
        if now['counts'][s] != then['counts'][s]:
            print(f"- {s}: {now['counts'][s]:,} → {then['counts'][s]:,}")
    print(f"매출 합계: {now['sales_total']:,}원 → {then['sales_total']:,}원")
    print('(같은 줄 수라도 내용이 고쳐진 줄은 원래대로 돌아가요. 되돌리기 전 지금 원장도 백업해서, 되돌리기도 다시 되돌릴 수 있어요)')
    Path(a.out).write_text(json.dumps({'원장': str(ledger), '원장 해시': file_hash(ledger), '백업': str(target), '사라지는 작업': lost,
                                       '만든 시각': now_str()}, ensure_ascii=False, indent=1), encoding='utf-8')


def cmd_apply(a):
    plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
    ledger, target = Path(plan['원장']), Path(plan['백업'])
    guard(ledger, plan['원장 해시'])
    if not target.exists():
        sys.exit('되돌릴 백업 파일이 없어졌어요. (원장은 그대로)')
    before = backup(ledger)
    tmp = ledger.with_name(f'.{ledger.stem}_tmp.xlsx')
    shutil.copy2(target, tmp)
    wb = openpyxl.load_workbook(tmp)
    append_rows(wb, '업로드기록', [{'일시': now_str(), '작업': '되돌리기', '파일': target.name, '매출': 0, '반품': 0, '취소': 0, '확인 필요': 0, '제외': 0,
                                  '메모': f'{target.name} 시점으로 되돌림 · 백업 {before.name}'}])
    wb.save(tmp)
    shutil.move(str(tmp), str(ledger))
    print(f'원장을 {target.name} 시점으로 되돌렸습니다.')
    print(f'되돌리기 직전 원장 백업: {before.name} (되돌리기를 취소하려면 이 백업으로 다시 되돌리면 돼요)')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p0 = sub.add_parser('list')
    p0.add_argument('--ledger', required=True)
    p1 = sub.add_parser('plan')
    p1.add_argument('--ledger', required=True)
    p1.add_argument('--backup', default='latest')
    p1.add_argument('--out', required=True)
    p2 = sub.add_parser('apply')
    p2.add_argument('--plan', required=True)
    a = ap.parse_args()
    {'list': cmd_list, 'plan': cmd_plan, 'apply': cmd_apply}[a.cmd](a)


if __name__ == '__main__':
    main()
