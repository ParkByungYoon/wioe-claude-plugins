"""파이썬 엔진 결과와 JS 엔진 결과를 행 순서·열·값까지 전부 비교."""
import json


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def main():
    py, js = json.load(open("py_results.json")), json.load(open("js_results.json"))
    bad = cells = rows = 0
    for k in py:
        a, b = py[k], js.get(k)
        probs = []
        if isinstance(a, dict) or isinstance(b, dict):
            probs.append(f'오류 py={a if isinstance(a, dict) else "-"} js={b if isinstance(b, dict) else "-"}')
        else:
            if len(a) != len(b):
                probs.append(f'행 수 py {len(a)} js {len(b)}')
            ca = set().union(*[x.keys() for x in a]) if a else set()
            cb = set().union(*[x.keys() for x in b]) if b else set()
            if ca != cb:
                probs.append(f'열 차이 py만 {sorted(ca - cb)} js만 {sorted(cb - ca)}')
            for i, (x, y) in enumerate(zip(a, b)):
                for c in ca & cb:
                    cells += 1
                    if not same(x.get(c), y.get(c)):
                        probs.append(f'{i}행 {c}: py={x.get(c)!r} js={y.get(c)!r}')
            rows += min(len(a), len(b))
        if probs:
            bad += 1
            print('불일치', k, '|', len(probs), '건 |', '; '.join(probs[:4]))
    print(f'레시피 {len(py) - bad}/{len(py)} 완전 일치 · 행 {rows}개 · 값 {cells}개 비교')


if __name__ == '__main__':
    main()
