"""위오이 원장 공통 함수: 원장 읽기/쓰기, 표준화 규칙, 주차 계산."""
import datetime as dt
import re
import shutil
from pathlib import Path

import openpyxl
import pandas as pd

LEDGER_NAME = '위오이_원장.xlsx'

# 원장 시트와 열 (순서 고정)
SHEETS = {
    '매출': ['일자', '년월', '주차', '판매처', '주문번호', '상품명', '수량', '금액', '출처', '등록일시'],
    '반품': ['일자', '년월', '주차', '판매처', '주문번호', '상품명', '수량', '금액', '출처', '등록일시'],
    '취소': ['일자', '년월', '주차', '판매처', '주문번호', '상품명', '수량', '금액', '출처', '등록일시'],
    '상품': ['상품명', '시즌', '판매가', '원가', '비고'],
    '입고': ['입고일', '시즌', '상품명', '차수', '수량', '출처', '등록일시'],
    '협찬': ['일자', '시즌', '상품명', '수량', '메모', '출처', '등록일시'],
    '월목표': ['년월', '목표그룹', '목표', '수수료율', '정산주기', 'MD PLAN 실적', '출처', '등록일시'],
    '시즌시트대조': ['상품명', '시즌', '시트 판매 합계'],
    '업로드기록': ['일시', '작업', '파일', '매출', '반품', '취소', '확인 필요', '제외', '메모'],
    '제외기록': ['일시', '판매처', '주문번호', '상품명', '사유'],
    '설정_판매처': ['파일 표기', '표준 판매처', '목표그룹', '금액 열', '비고'],
    '설정_사이즈': ['파일 표기', '표준 사이즈'],
    '설정_별칭': ['파일 상품명 (사이즈 제외)', '정식 상품명 (사이즈 제외)'],
    '설정_기타': ['항목', '값', '설명'],
}

SIZES = {'FREE', 'S', 'M', 'L', 'XS', 'XL'}


def now_str():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')


def week_label(d):
    """주차: 일요일 시작, 달이 바뀌면 새로 1주 (기존 수기 기록 795일 중 776일과 일치하는 규칙)."""
    first = d.replace(day=1)
    wd = (first.weekday() + 1) % 7  # 일요일=0
    return f'{d.month}월{(d.day + wd - 1) // 7 + 1}주'


def clean(s):
    if s is None:
        return ''
    if isinstance(s, float) and s != s:
        return ''
    return str(s).replace('\t', '').strip()


def order_key(no):
    """중복 판정용 주문번호. 16자리 이상 숫자는 엑셀이 끝자리를 뭉개는 일이 있어 앞 13자리만 비교."""
    o = clean(no)
    if o.endswith('.0'):
        o = o[:-2]
    if len(o) >= 16 and re.fullmatch(r'\d+', o):
        return o[:13]
    return o


def to_date(v):
    if v is None or v == '':
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = str(v).strip()[:10]
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        try:
            t = pd.to_datetime(s)
            return None if pd.isna(t) else t.date()
        except Exception:
            return None


def ledger_path(folder):
    return Path(folder) / LEDGER_NAME


def read_sheet(path, name):
    """원장 시트를 DataFrame으로. 열은 SHEETS 정의 순서로 맞춤."""
    df = pd.read_excel(path, sheet_name=name, dtype=object)
    df = df.dropna(how='all')
    for c in SHEETS[name]:
        if c not in df.columns:
            df[c] = None
    return df[SHEETS[name]]


def read_settings(path):
    ch = read_sheet(path, '설정_판매처')
    sz = read_sheet(path, '설정_사이즈')
    al = read_sheet(path, '설정_별칭')
    etc = read_sheet(path, '설정_기타')
    channels = {clean(r['파일 표기']): dict(std=clean(r['표준 판매처']), group=clean(r['목표그룹']) or clean(r['표준 판매처']), amount=clean(r['금액 열']))
                for _, r in ch.iterrows() if clean(r['파일 표기'])}
    sizes = {clean(r['파일 표기']).upper(): clean(r['표준 사이즈']) for _, r in sz.iterrows() if clean(r['파일 표기'])}
    alias = {clean(r['파일 상품명 (사이즈 제외)']): clean(r['정식 상품명 (사이즈 제외)']) for _, r in al.iterrows() if clean(r['파일 상품명 (사이즈 제외)'])}
    other = {clean(r['항목']): r['값'] for _, r in etc.iterrows() if clean(r['항목'])}
    return dict(channels=channels, sizes=sizes, alias=alias, other=other)


def backup(path):
    """원장을 같은 폴더의 '원장_백업' 폴더에 시각을 붙여 복사."""
    path = Path(path)
    bdir = path.parent / '원장_백업'
    bdir.mkdir(exist_ok=True)
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y%m%d_%H%M%S')
    dest = bdir / f'{path.stem}_{stamp}{path.suffix}'
    shutil.copy2(path, dest)
    return dest


def append_rows(wb, sheet, rows):
    """시트 맨 아래에 행 추가 (기존 서식·수기 입력은 건드리지 않음)."""
    ws = wb[sheet]
    cols = SHEETS[sheet]
    last = ws.max_row
    while last > 1 and all(ws.cell(last, i + 1).value in (None, '') for i in range(len(cols))):
        last -= 1
    for r in rows:
        last += 1
        for i, c in enumerate(cols):
            v = r.get(c)
            if isinstance(v, float) and v != v:
                v = None
            cell = ws.cell(last, i + 1, v)
            if c in ('일자', '입고일') and isinstance(v, (dt.date, dt.datetime)):
                cell.number_format = 'yyyy-mm-dd'
            if c == '주문번호':
                cell.number_format = '@'
    return len(rows)


def ledger_frames(path):
    """원장 전체를 계산용 DataFrame dict로. 빈 년월·주차는 일자로 채움 (엑셀에 직접 입력한 행 대응)."""
    out = {}
    for name in ['매출', '반품', '취소']:
        df = read_sheet(path, name)
        df['일자'] = df['일자'].map(to_date)
        df = df[df['일자'].notna()].copy()
        df['년월'] = df['일자'].map(lambda d: d.strftime('%Y-%m'))
        df['주차'] = df['일자'].map(week_label)
        df['판매처'] = df['판매처'].map(clean)
        df['주문번호'] = df['주문번호'].map(lambda v: clean(v)[:-2] if clean(v).endswith('.0') else clean(v))
        df['상품명'] = df['상품명'].map(clean)
        df['수량'] = pd.to_numeric(df['수량'], errors='coerce').fillna(0).astype(int)
        df['금액'] = pd.to_numeric(df['금액'], errors='coerce').fillna(0).round().astype(int)
        out[name] = df
    for name in ['상품', '입고', '협찬', '월목표', '시즌시트대조', '업로드기록', '제외기록']:
        out[name] = read_sheet(path, name)
    return out
