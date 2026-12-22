# ID 규약

- 상태: **Draft**
- 근거: [0002](../decisions/0002-data-scope-kbo-and-mlb.md), [0011](../decisions/0011-person-id-by-league-prefix.md)

## game_id

Retrosheet 규약을 따른다: `<홈팀 3자 코드>YYYYMMDD<N>` (N 은 더블헤더 번호: 0 단일, 1·2 더블헤더).
팀 코드는 KBO 의 2글자 코드가 아니라 franchise 에 부여한 3자 코드를 쓴다. (코드 목록은 미정)

## person_id

8자이고 형식으로 리그를 구분한다. ([0011](../decisions/0011-person-id-by-league-prefix.md))

- MLB: Retrosheet ID 그대로. 예: `ohtas001`
- KBO: `kbo` + KBO 사이트 선수 코드 5자리. 예: `kbo12345`
- 여러 리그를 뛴 선수를 잇는 매핑 테이블은 필요해질 때 추가한다.
- 이벤트 파일에는 `biofile0.csv` 에 없는 ID 가 있다: 기록원(`info,oscorer`)의 `*701` 형태 ID, 자리표시자 `(none)`. 웨어하우스에는 넣지 않는다.

## franchise / team_season

개명 구단(예: SK→SSG, 넥센→키움)을 다루기 위해 구단 계보와 시즌별 팀 이름을 분리한다.

- `franchise`: 연속되는 구단. 3자 코드는 여기에 둔다.
- `team_season(franchise, season, league, name, park)`: 시즌별 이름·소속·구장.

세부 컬럼은 [schema](schema.md) 에서 정한다.
