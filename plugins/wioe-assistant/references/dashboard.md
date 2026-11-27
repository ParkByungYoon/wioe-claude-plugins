# 대시보드 만들기·갱신

대시보드는 claude.ai의 Data(대시보드) 유형 아티팩트다. 페이지 코드는 `${CLAUDE_PLUGIN_ROOT}/dashboard/`, 데이터 정의는 `dashboard/datasets.json`에 있다. 아티팩트 도구(이름에 `claude-artifacts`가 들어간 도구 또는 Artifact 도구)를 쓴다. 도구 설명과 Data 유형의 안내(SKILL.md)가 우선이다.

## 공유 범위 확인 (매번 먼저)
대시보드에는 원가·매출이 들어 있다. 갱신 전에 아티팩트 정보를 읽어(get_artifact) 공유 범위(read)를 확인한다.
- `owner`(나만) 또는 `users`/`org`(지정한 사람·조직): 진행한다. 도구가 요구하면 shared_live에 그 값을 그대로 넣는다.
- `public`(링크가 있는 누구나): **데이터를 올리지 않는다.** "대시보드가 링크만 있으면 누구나 볼 수 있게 공유돼 있어요. 원가와 매출이 들어 있어서, 공유를 '조직' 또는 '특정 사람'으로 바꾼 뒤 다시 말씀해주세요"라고 알리고 멈춘다. 공유 범위는 도구로 바꿀 수 없다 — 사용자가 claude.ai의 공유 메뉴에서 바꾼다.

## 처음 만들기 (wioe-setup에서)
1. Data 유형으로 아티팩트를 만든다 (제목: `위오이 매출·재고 대시보드`). 결과의 slug와 URL을 기록한다.
2. `위오이_프로그램/대시보드데이터/`의 JSON 9개를 아티팩트 자산으로 올린다 (upload_asset). 각 url(`/_blob/...`)을 기록한다.
3. 저장소 문서를 쓴다 (db_write, 한 번에 64KB 이하):
   - `dash/meta`, `dash/params`: datasets.json 값 그대로 (set).
   - `datasets/<id>` (files 9개): `{title, description, schedule, source: {kind: "file", url, name: "<id>.json", format: "json"}, updated: {at: <지금 ISO 시각>, by: "Claude"}}` (set).
   - `datasets/<id>` (stores 3개): `{title, description, source: {kind: "store", path}}` (set).
   - `files/<이름>` (page_files 순서대로 xlsx.js, calc.js, draw.js, ui.js, index.html): `{text: <파일 내용 그대로>}`. 파일을 Read로 읽어 내용을 한 글자도 바꾸지 말고 넣는다. 한 호출에 1~2개 파일.
4. 원장에 주소를 적는다: `python3 set_setting.py --ledger <원장> --key "대시보드 주소" --value "<URL>"`. 대시보드 slug도 함께 적는다: `--key "대시보드 slug" --value "<slug>"`.
5. 페이지 점검: db_whoami로 내 id를 얻고 `data/users/<id>/check`, `runs`를 읽는다. `failed`면 내용을 보고 고친다. `not_shown`/없음이면 사용자에게 대시보드를 한 번 열어달라고 한다.

## 갱신하기 (발주서 정리·대시보드 갱신 끝에)
1. 공유 범위 확인 (위).
2. 대시보드 입력값 → 원장: `data/team/targets`, `data/team/stock_in`, `data/team/sponsor`를 db_list로 모두 읽는다(각 문서의 id·version 기록). `원장반영`이 없는 행을 `{"targets":[...], "stock":[...], "sponsor":[...]}` 형태(각 행에 id 포함)로 inputs.json에 써서 `sync_inputs.py`를 실행한다. 출력의 id들에 db_write `update`로 `{"원장반영": "<지금 시각>"}`을 표시한다(ifVersion 필수, 50개씩). 행을 지우지 않는다.
3. `build_dashboard_data.py --ledger <원장> --out <위오이_프로그램/대시보드데이터>` 실행.
4. 만든 JSON 9개를 스테이징해 upload_asset으로 올린다.
5. 각 `datasets/<id>`를 db_get으로 읽어 이전 url을 기록한 뒤, db_write `update`로 `source.url`과 `updated`만 바꾼다(ifVersion 필수).
6. 이전 자산은 다른 데이터셋이 쓰지 않는 것만 delete_asset으로 지운다 (이 플러그인이 올린 데이터 사본이다. 원본은 원장).
7. 페이지 코드가 플러그인 버전보다 오래됐으면(`dash/meta.pluginVersion`이 VERSION과 다르면) files/*를 다시 쓰고 `dash/meta`에 `pluginVersion`을 update한다.
8. check·runs를 읽어 오류가 있으면 알린다.

## 데이터셋 열 (페이지 코드가 읽는 이름)
- sales/returns/cancels: 일자, 년월, 주차, 판매처, 목표그룹, 주문번호, 상품명, 수량, 금액
- products: 상품명, 시즌, 판매가, 원가 · stock_hist: 시즌, 상품명, 차수, 수량, 입고일, 출처 · sponsor_hist: 시즌, 상품명, 수량, 일자, 메모, 출처
- targets_hist: 년월, 목표그룹, 목표, 수수료율, 정산주기, MD PLAN 실적, 출처 · season_sheet: 상품명, 시즌, 시트 판매 합계 · imports: 일시, 작업, 파일, 매출, 반품, 취소, 확인 필요, 제외, 메모
