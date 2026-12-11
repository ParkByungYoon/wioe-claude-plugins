import json
from compare import same
py, js = json.load(open('py_edge.json')), json.load(open('js_edge.json'))
ok = 0
for k in py:
    a, b = py[k], js[k]
    if k.startswith('X'):
        good = isinstance(a, dict) and isinstance(b, dict)
    elif isinstance(a, dict) or isinstance(b, dict):
        good = False
    else:
        good = len(a) == len(b) and all(set(x) == set(y) and all(same(x[c], y[c]) for c in x) for x, y in zip(a, b))
    ok += good
    if not good: print('불일치', k)
print(f'경계 사례 {ok}/{len(py)} 일치 (정상 {sum(1 for k in py if k.startswith("E"))}, 거절 {sum(1 for k in py if k.startswith("X"))})')
