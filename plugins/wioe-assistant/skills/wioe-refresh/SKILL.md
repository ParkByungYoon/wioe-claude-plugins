---
name: wioe-refresh
description: 위오이 대시보드 갱신. 원장 엑셀을 직접 고친 뒤(월목표·입고·협찬·자사몰 매출 입력, 설정 변경) 대시보드에 반영하고, 대시보드 입력 탭에서 저장한 값을 원장으로 옮긴다. "대시보드 갱신해줘", "대시보드 업데이트", "원장 반영해줘", "입력한 거 원장에 옮겨줘" 같은 요청에 쓴다.
---

# 위오이 대시보드 갱신

`${CLAUDE_PLUGIN_ROOT}/references/environment.md`와 `${CLAUDE_PLUGIN_ROOT}/references/dashboard.md`를 읽고 따른다.

1. 원장(`위오이_원장.xlsx`)과 대시보드 주소·slug(원장 `설정_기타`, `set_setting.py --key "대시보드 slug"`로 읽기)를 찾는다. 대시보드가 없으면 처음 설정(wioe-setup)의 6번만 실행할지 묻는다.
2. 사용자가 원장 엑셀을 열어둔 채라면 저장했는지 확인한다 (저장 안 한 변경은 반영되지 않음).
3. `references/dashboard.md`의 "갱신하기"를 끝까지 한다.
4. 보고: 원장으로 옮긴 입력(월목표·입고·협찬 줄 수), 대시보드 갱신 시각, 매출 합계 변화가 있으면 전과 후 숫자(build_dashboard_data.py 출력의 sales_total 비교). 실패한 단계가 있으면 어디까지 됐는지.
