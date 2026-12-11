#!/bin/sh
# 두 엔진(scripts/recipe_engine.py · dashboard/recipe.js)이 같은 결과를 내는지 검증.
# 사용: sh tests/recipe/run_all.sh <대시보드데이터 폴더>   (build_dashboard_data.py가 만든 JSON 폴더)
set -e
cd "$(dirname "$0")"
python3 -c "import json; from recipes import R, GLOSSARY; json.dump({'glossary': GLOSSARY, 'requests': [{'id': q['id'], 'recipe': q['recipe']} for q in R if q['recipe']]}, open('recipes.json', 'w'), ensure_ascii=False)"
python3 edge.py
python3 run_py.py "$1"
node run_js.js "$1"
python3 compare.py
python3 compare_edge.py
