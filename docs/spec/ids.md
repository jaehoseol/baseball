# ID 규약

- 상태: **Draft**
- 근거: [0002](../decisions/0002-data-scope-kbo-and-mlb.md)

## game_id

Retrosheet 규약을 따른다: `<홈팀 3자 코드>YYYYMMDD<N>` (N 은 더블헤더 번호: 0 단일, 1·2 더블헤더).
팀 코드는 KBO 의 2글자 코드가 아니라 franchise 에 부여한 3자 코드를 쓴다. (코드 목록은 미정)

## person_id

- 내부 ID 는 불투명(opaque) 값이다. 이름에서 만들지 않는다. 한글 이름에는 Retrosheet 식(성 4자 + 이름 1자 + 번호) 규칙을 적용할 수 없다.
- 이벤트 파일 안에서는 8자 형태로 쓴다. 예: `k0000123` (형식은 확정 전).
- 외부 ID 와의 매핑은 `person_source_id(person_id, source, source_id)` 로 한다.
  - MLB: Retrosheet ID(`biofile0.csv` 의 `id`)를 그대로 `source = 'retrosheet'` 로 매핑한다. ([sources-retrosheet](sources-retrosheet.md))
  - 이벤트 파일에는 `biofile0.csv` 에 없는 ID 가 있다: 기록원(`info,oscorer`)의 `*701` 형태 ID, 자리표시자 `(none)`.
  - KBO: KBO 사이트의 선수 코드를 `source = 'kbo'` 로 매핑한다.
- 동명이인과 개명은 이 매핑 테이블에서만 처리한다.

## franchise / team_season

개명 구단(예: SK→SSG, 넥센→키움)을 다루기 위해 구단 계보와 시즌별 팀 이름을 분리한다.

- `franchise`: 연속되는 구단. 3자 코드는 여기에 둔다.
- `team_season(franchise, season, league, name, park)`: 시즌별 이름·소속·구장.

세부 컬럼은 [schema](schema.md) 에서 정한다.
