"""파이썬 엔진(recipe_engine.py)으로 시험 레시피·경계 사례를 실행해 py_*.json으로 저장."""
import json, math, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'plugins/wioe-assistant/scripts'))
import recipe_engine as E  # noqa: E402
from recipes import R, GLOSSARY  # noqa: E402
D = Path(sys.argv[1])
rows = {n: json.loads((D / f'{n}.json').read_text(encoding='utf-8'))['rows'] for n in E.DATASET.values()}
data = E.Data(rows)
def clean(v):
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)) or str(v) in ('NaT', 'nan'): return None
    except Exception: pass
    if hasattr(v, 'item'): v = v.item()
    if isinstance(v, float) and math.isinf(v): return 'inf' if v > 0 else '-inf'
    return v
def run(r):
    try:
        return [{k: clean(v) for k, v in row.items()} for row in E.run(r, data, GLOSSARY).to_dict('records')]
    except Exception as e:  # noqa: BLE001
        return {'오류': f'{type(e).__name__}: {e}'}
json.dump({q['id']: run(q['recipe']) for q in R if q['recipe']}, open(HERE / 'py_results.json', 'w'), ensure_ascii=False)
spec = json.loads((HERE / 'edge.json').read_text(encoding='utf-8'))
json.dump({k: run(r) for g in ('ok', 'bad') for k, r in spec[g].items()}, open(HERE / 'py_edge.json', 'w'), ensure_ascii=False)
