# 0002 데이터 범위: KBO 와 MLB

- 상태: Accepted. 단, `person_source_id` 를 처음부터 둔다는 부분은 [0011](0011-person-id-by-league-prefix.md) 이 대체한다
- 날짜: 2026-12-12

## 맥락

기존 시스템은 KBO 2009~2021 시즌만 다뤘다. 모델 일반화와 파서 검증 기준(oracle)이 필요하다.

## 결정

범위는 KBO(2009 이전 시즌 포함)와 MLB Retrosheet 공개 데이터로 한다. 그 외 리그(NPB, 마이너 등)는 이번 범위가 아니다.

## 결과

- `baseball.retro` 는 MLB Retrosheet 파일을 파서 없이 그대로 읽는다.
- 이벤트 수가 천만 행 단위로 늘어나므로 저장 방식은 [0003](0003-files-canonical-parquet-duckdb.md) 을 따른다.
- 다중 리그 확장을 위해 `league`, `franchise`, `person_source_id` 구조를 처음부터 둔다. ([ids](../spec/ids.md))
- KBO 2009 이전 중계 텍스트가 실제로 남아 있는지는 확인하지 못했다. ([open-questions](../open-questions.md))

## 검토한 대안

- KBO 2009~2021 고정: 일반화·검증 기준이 없어 기각.
- 다른 리그까지 구현: 구조만 확보하고 구현은 보류.
