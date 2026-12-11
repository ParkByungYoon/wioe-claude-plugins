# 레시피 엔진 동등성 시험

`plugins/wioe-assistant/scripts/recipe_engine.py`(파이썬)와 `plugins/wioe-assistant/dashboard/recipe.js`(화면)가 같은 결과를 내는지 확인합니다.

```
sh tests/recipe/run_all.sh <대시보드데이터 폴더>
```

대시보드데이터 폴더는 `build_dashboard_data.py --ledger <원장> --out <폴더>`가 만든 JSON 폴더입니다(원장 데이터라 저장소에는 없음). 필요: python3 + pandas, node.

- `recipes.py`: 실제 요청에서 뽑은 레시피 41개 (기본 화면·지표·피드백·매출 질문·MD PLAN·판매데이터)
- `edge.py`: 경계 사례 29건 (동점 정렬, 빈 결과, 0 나누기, 빈 묶음 값, 반올림, 용어 덧붙이기, 잘못된 레시피 8종 거절)
- 결과는 행 순서·열·값까지 비교합니다. 2026-12-11 원장 기준 41/41, 29/29 일치.
