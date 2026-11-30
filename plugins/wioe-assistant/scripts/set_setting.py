"""원장 설정_기타 시트의 값을 바꾸거나 읽는다.

사용: python set_setting.py --ledger <원장.xlsx> --key "대시보드 주소" [--value "https://claude.ai/artifact/..."]
--value가 없으면 현재 값을 출력만 한다.
"""
import argparse
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
from wioe_common import backup, guard  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--key', required=True)
    ap.add_argument('--value')
    a = ap.parse_args()
    wb = openpyxl.load_workbook(a.ledger)
    ws = wb['설정_기타']
    row = next((r for r in range(2, ws.max_row + 1) if str(ws.cell(r, 1).value or '').strip() == a.key), None)
    if a.value is None:
        print('' if row is None else (ws.cell(row, 2).value or ''))
        return
    guard(a.ledger)
    backup(a.ledger)
    if row is None:
        row = ws.max_row + 1
        ws.cell(row, 1, a.key)
    ws.cell(row, 2, a.value)
    wb.save(a.ledger)
    print(f'{a.key} = {a.value}')


if __name__ == '__main__':
    main()
