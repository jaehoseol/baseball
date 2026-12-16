# 0009 단일 네임스페이스와 역할 이름

- 상태: Accepted
- 날짜: 2026-12-16

## 맥락

초안의 이름(`bbcore`, `bbdb`, `bbml`, `kbo_collector`, `kbo_parser`)에는 문제가 있었다.

- `bb` 접두어는 baseball 의 약자로 모호하고, 저장소 이름이 이미 `baseball` 이다.
- `core` 는 무관한 코드가 쌓이는 이름이다. 기존 `common.common` 이 그랬다.
- `bbdb` 는 DB 가 아니라 Parquet/DuckDB 적재 계층이다. ([0003](0003-files-canonical-parquet-duckdb.md))
- `bbml` 은 학습과 예측을 한 패키지에 묶는다. 요구는 둘의 분리였고, 두 쪽이 공유하는 피처 계산(기존에 정규화가 어긋났던 지점)의 자리가 없었다.
- MLB Retrosheet 도 데이터 소스인데 수집 모듈이 없었고, KBO 두 패키지가 공유할 KBO 지식의 자리도 없었다.

## 결정

단일 네임스페이스 `baseball` 아래에 역할 이름을 쓴다.

`baseball.retro`, `baseball.warehouse`, `baseball.features`, `baseball.learn`, `baseball.predict`,
`baseball.sources.retrosheet`, `baseball.sources.kbo.collect`, `baseball.sources.kbo.parse`.

의존성 규칙과 책임은 [docs/README.md](../README.md) 에 둔다. `core`/`common`/`utils` 패키지는 만들지 않는다.

## 결과

- KBO 지식이 `baseball.sources.kbo` 한 곳에 갇힌다. 규칙이 폴더 구조로 드러난다.
- 학습과 서빙이 `baseball.features` 를 공유해서 피처 불일치를 구조로 막는다.
- 새 소스(리그)는 `baseball.sources.<이름>` 으로 같은 모양으로 추가한다.
- 하나의 `pyproject` 로 관리한다. 하위 패키지를 따로 배포해야 할 필요가 생기면 그때 분리한다.
- 이 결정 이전에 쓴 문서(0002, 0004, 0006, 스펙)의 이름은 이 ADR 에 맞춰 바꿨다. 초안 직후라 이름만 바뀌었고 결정 내용은 같다.

## 검토한 대안

- 패키지별 독립 배포(`retro`, `warehouse` 등을 각각 별도 프로젝트로): 경계가 빌드 수준에서 강제되지만 초기 설정·버전 관리 비용이 크다. 보류.
- 기존 이름 유지: 위 문제들이 그대로 남아 기각.
