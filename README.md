# 위오이 Claude 플러그인

위오이 매출·재고 관리를 위한 Claude 플러그인 저장소입니다. 데이터(원장, 매출 기록)는 이 저장소에 없고 대표님 PC의 원장 엑셀에만 있습니다.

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
