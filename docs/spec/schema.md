# Parquet/DuckDB 스키마 개요

- 상태: **Draft** (컬럼 수준은 미정)
- 근거: [0003](../decisions/0003-files-canonical-parquet-duckdb.md)

정본(이벤트 파일)에서 `baseball.warehouse` 가 적재하는 분석용 테이블이다. 언제든 파일에서 다시 만들 수 있다.

## 테이블 영역

| 영역 | 테이블 |
|---|---|
| 마스터 | `league`, `franchise`, `team_season`, `park`, `person`, `person_source_id` |
| 경기 | `game`, `game_lineup`(선발과 교체), `game_linescore` |
| 이벤트 | `event`(플레이 1행 + 직전 상태), `event_runner_advance` |
| 파생 | `pitching_change`(`sub` 에서 파생), `player_daily_stat`(as-of 임베딩 입력) |
| ML | `model_version`, `prediction`, `embedding` |

## `event` 의 직전 상태

이닝, 공격팀, 아웃, 주자(1·2·3루), 점수, 타자, 투수, 투구 수, 이벤트 결과를 한 행에 둔다.
정확한 컬럼과 타입은 `baseball.retro` 상태 엔진 구현과 함께 정한다.

## 키

- 경기 단위: `game_id`
- 이벤트 단위: `(game_id, event_seq)`
- 예측: `(game_id, event_seq, model_version)`
- 임베딩: `(person_id, kind, as_of_date, version)` ([ml](ml.md))
