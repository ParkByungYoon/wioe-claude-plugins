# 위오이 Claude 플러그인

위오이 매출·재고 관리를 위한 Claude 플러그인 저장소입니다. 데이터(원장, 매출 기록)는 이 저장소에 없고 PC의 원장 엑셀에만 있습니다.

## 설치 (처음 한 번)
1. claude.ai 또는 Claude 데스크톱 앱 → **Customize → Plugins → Add marketplace**
2. 이 저장소 주소(`owner/repo`)를 입력
3. 목록에 나온 **wioe-assistant**를 **Install**
4. 데스크톱 앱에서 위오이 폴더를 연결하고 "위오이 처음 설정해줘"

## 업데이트
마켓플레이스에서 **Check for updates**를 누르거나 **Sync automatically**를 켜 두면 새 버전을 받습니다.

## 수정하는 사람에게
- 플러그인 코드: `plugins/wioe-assistant/`
- 고칠 때마다 `plugins/wioe-assistant/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `plugins/wioe-assistant/scripts/VERSION`, `plugins/wioe-assistant/dashboard/datasets.json`의 `pluginVersion`을 같은 버전으로 올리고 `CHANGELOG.md`에 적습니다.
- 버전이 오르면 PC의 `위오이_프로그램` 폴더와 대시보드 화면이 다음 실행 때 자동으로 새 버전으로 바뀝니다.
- 대시보드 구성의 계산 규칙은 두 곳에 같게 있습니다: `scripts/recipe_engine.py`(미리보기·검산)와 `dashboard/recipe.js`(화면). 한쪽을 고치면 다른 쪽도 고치고 `sh tests/recipe/run_all.sh <대시보드데이터 폴더>`로 두 엔진 결과가 같은지 확인합니다(레시피 41개, 경계 사례 29건). 화면 반올림·형식 규칙도 `dashboard_layout.py`와 `dashboard/widgets.js`에 같게 있습니다.
- 용어집(`scripts/glossary.json`)을 바꾸면 기존 위젯 숫자가 바뀔 수 있으니 CHANGELOG에 적습니다.
- 예외 요청(대시보드 '데이터 점검' 탭)은 레시피로 표현할 수 없던 요청입니다. 자주 나오는 종류는 레시피 항목으로 추가하는 것을 검토합니다(두 엔진 모두).
