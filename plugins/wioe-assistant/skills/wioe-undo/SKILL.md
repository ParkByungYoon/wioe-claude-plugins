---
name: wioe-undo
description: 위오이 원장 되돌리기. 발주서 정리·원장 고치기·설정 변경·되돌리기 직전 상태로 원장을 되돌린다. "방금 거 되돌려줘", "원장 되돌려줘", "어제 정리한 거 취소해줘", "실수했어 원래대로 해줘", "백업으로 돌려줘" 같은 요청에 쓴다.
---

# 위오이 원장 되돌리기

먼저 `${CLAUDE_PLUGIN_ROOT}/references/environment.md`를 읽고 따른다.

1. **어느 시점으로?** "방금 거"면 `latest`. 그 밖이면 목록을 보여주고 고르게 한다.
   ```
   python3 restore_ledger.py list --ledger "<원장>"
   ```
   각 백업 옆에 "이 작업 직전 상태: 발주서 정리 (시각)"처럼 나온다. 그 작업을 없던 일로 하려면 그 백업을 고른다.
2. **미리보기** (원장은 바뀌지 않음)
   ```
   python3 restore_ledger.py plan --ledger "<원장>" --backup latest|<백업 이름> --out "$HOME/wioe_work/restore.json"
   ```
   종료 코드 4면 "엑셀에서 원장을 저장하고 닫아주세요". 출력의 "되돌리면 사라지는 작업", 시트별 줄 수 변화, 매출 합계 변화를 그대로 보여준다. 엑셀에서 직접 고친 내용은 기록에 안 남아 목록에 없지만 함께 사라질 수 있다고 알린다. 그리고 "이 시점으로 되돌릴까요?"라고 묻는다.
3. **반영** (확인 받은 뒤)
   ```
   python3 restore_ledger.py apply --plan "$HOME/wioe_work/restore.json"
   ```
   종료 코드 3이면 미리보기 뒤 원장이 바뀐 것 → 원장을 닫았는지 확인하고 2번부터 다시.
4. `${CLAUDE_PLUGIN_ROOT}/references/dashboard.md`의 "갱신하기"로 대시보드를 맞춘다.
5. 보고: 되돌린 시점, 사라진 작업, 매출 합계 변화. 되돌리기 직전 원장도 백업됐으니 "되돌리기를 취소하려면 다시 '방금 거 되돌려줘'라고 하면 된다"고 알린다.
