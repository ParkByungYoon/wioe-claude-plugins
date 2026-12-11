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


LOCKED_MSG = ('원장이 엑셀에서 열려 있어요. 엑셀에서 원장을 저장하고 닫은 뒤 다시 요청해주세요. '
              '열어 둔 채로 고치면 나중에 엑셀에서 저장할 때 Claude가 고친 내용이 덮어써질 수 있어요.')
CHANGED_MSG = ('미리보기를 만든 뒤 원장이 바뀌었어요 (엑셀에서 저장했거나 다른 작업이 있었어요). '
               '엑셀에서 원장을 닫아주세요. 바뀐 원장으로 미리보기를 다시 만들어 확인받은 뒤 반영할게요. (원장은 그대로예요)')
EXIT_LOCKED, EXIT_CHANGED = 4, 3


def excel_open(path):
    """엑셀(또는 LibreOffice)이 원장을 열고 있으면 같은 폴더에 잠금 파일이 생긴다."""
    p = Path(path)
    names = [f'~${p.name}', f'.~lock.{p.name}#']
    if len(p.name) > 2:
        names.append(f'~${p.name[2:]}')  # 엑셀은 긴 이름의 앞 두 글자를 바꿔 쓰기도 함
    return any((p.parent / n).exists() for n in names)


def file_hash(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def guard(path, expected_hash=None):
    """원장을 바꾸기 직전 확인: 엑셀에서 열려 있거나, 미리보기 이후 바뀌었으면 멈춘다."""
    import sys
    if excel_open(path):
        print(LOCKED_MSG)
        sys.exit(EXIT_LOCKED)
    if expected_hash and file_hash(path) != expected_hash:
        print(CHANGED_MSG)
        sys.exit(EXIT_CHANGED)


_FORMULA_OK = re.compile(r'^=[\d+\-*/(). ,]+$')


def to_num(v):
    """숫자 칸 읽기. 엑셀에 '=59000-17700'처럼 직접 넣은 수식은 계산해서 읽는다(저장 후 계산값이 없을 때 대비)."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return None if v != v else float(v)
    s = str(v).strip().replace(',', '')
    if not s:
        return None
    if s.startswith('=') and _FORMULA_OK.match(s):
        try:
            return float(eval(s[1:], {'__builtins__': {}}))
        except Exception:
            return None
    try:
        return float(s)
    except ValueError:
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
    n = 2
    while dest.exists():  # 같은 초에 두 번 백업해도 덮어쓰지 않게
        dest = bdir / f'{path.stem}_{stamp}_{n}{path.suffix}'
        n += 1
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
    return last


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
        df['수량'] = df['수량'].map(to_num).fillna(0).astype(int)
        df['금액'] = df['금액'].map(to_num).fillna(0).round().astype(int)
        out[name] = df
    for name in ['상품', '입고', '협찬', '월목표', '시즌시트대조', '업로드기록', '제외기록']:
        out[name] = read_sheet(path, name)
    return out


def stock_table(L):
    """상품별 현재고 = 총입고 − 판매 + 반품 + 취소 − 협찬 (대시보드와 같은 식)."""
    from collections import defaultdict
    t = defaultdict(lambda: {'입고': 0, '판매': 0, '반품': 0, '취소': 0, '협찬': 0})
    for r in L['입고'].itertuples():
        if clean(r.상품명):
            t[clean(r.상품명)]['입고'] += int(to_num(r.수량) or 0)
    for r in L['협찬'].itertuples():
        if clean(r.상품명):
            t[clean(r.상품명)]['협찬'] += int(to_num(r.수량) or 0)
    for name, key in (('매출', '판매'), ('반품', '반품'), ('취소', '취소')):
        for r in L[name].itertuples():
            if r.상품명 in t:
                t[r.상품명][key] += int(r.수량)
    return {k: {**v, '현재고': v['입고'] - v['판매'] + v['반품'] + v['취소'] - v['협찬']} for k, v in t.items()}
