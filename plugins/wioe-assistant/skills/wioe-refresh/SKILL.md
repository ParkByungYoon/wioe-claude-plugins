---
name: wioe-refresh
description: 위오이 대시보드 갱신. 원장 엑셀을 직접 고친 뒤(월목표·입고·협찬·자사몰 매출 입력, 설정 변경) 대시보드를 원장에 맞춘다. 플러그인이 업데이트된 뒤 대시보드 화면을 새 버전으로 바꿀 때도 쓴다. "대시보드 갱신해줘", "대시보드 업데이트", "엑셀 고쳤어 반영해줘" 같은 요청에 쓴다.
---

# 위오이 대시보드 갱신

`${CLAUDE_PLUGIN_ROOT}/references/environment.md`와 `${CLAUDE_PLUGIN_ROOT}/references/dashboard.md`를 읽고 따른다. 원장은 읽기만 한다.

1. 원장(`위오이_원장.xlsx`)과 대시보드 slug(`set_setting.py --key "대시보드 slug"`로 읽기)를 찾는다. 대시보드가 없으면 처음 설정(wioe-setup)의 6번만 실행할지 묻는다.
2. 원장이 엑셀에서 열려 있으면(같은 폴더에 `~$위오이_원장.xlsx`) "엑셀에서 원장을 저장하고 닫아주세요"라고 안내하고 기다린다. 저장하지 않은 변경은 반영되지 않는다.
3. `references/dashboard.md`의 "갱신하기"를 끝까지 한다.
4. 보고: 갱신 시각, 매출 합계(build_dashboard_data.py 출력의 sales_total)가 지난번과 다르면 전과 후. 실패한 단계가 있으면 어디까지 됐는지. 추가 위젯 점검(`dashboard_layout.py check`)에서 문제가 나온 위젯이 있으면 함께.
