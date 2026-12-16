# 미결 항목

결정되면 ADR 또는 스펙으로 옮기고 이 문서에서 지운다.

| # | 항목 | 필요한 시점 | 관련 |
|---|---|---|---|
| 1 | KBO 2009 이전 중계 텍스트(play-by-play)가 사이트에 남아 있는가, 형식은 어떤가 | KBO 어댑터 착수 전 | [0002](decisions/0002-data-scope-kbo-and-mlb.md) |
| 2 | KBO 전용 투구 정보(구종, 구속 등)의 sidecar 형식 | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 3 | Retrosheet 문법이 허용하는 최소 이벤트 형태(수비 연쇄 생략 범위) | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 4 | Chadwick(`cwevent`)을 외부 판정기로 쓸 수 있는가 | `baseball.retro` 검증기 설계 시 | [kbo-adapter](spec/kbo-adapter.md) |
| 5 | franchise 3자 코드 목록, `person_id` 8자 형식 | `baseball.retro` 착수 시 | [ids](spec/ids.md) |
| 6 | 투수 교체 라벨의 시점 정의 | `baseball.features`·`learn` 착수 시 | [ml](spec/ml.md) |
| 7 | Player2Vec 집계 지표, 최근 N경기 N, 잠재 차원 | `baseball.features`·`learn` 착수 시 | [ml](spec/ml.md) |
| 8 | 서빙용 서버 DB 가 필요해지는 조건 | 서빙 요구가 생길 때 | [0003](decisions/0003-files-canonical-parquet-duckdb.md) |
| 9 | `biofile0.csv` 의 키·몸무게는 현재 기준 한 값이다. as-of 방식에서 Player2Vec 입력으로 써도 되는가(시점 누수) | `baseball.features` 착수 시 | [0008](decisions/0008-player2vec-as-of.md) |
| 10 | 기록원(`oscorer`) ID 를 `person` 에 넣을 것인가, 별도로 둘 것인가 | `baseball.warehouse` 착수 시 | [ids](spec/ids.md) |
| 11 | 1969 이전 누락 경기를 상태 엔진 검증에서 어떻게 구분하나 | `baseball.retro` 검증기 설계 시 | [sources-retrosheet](spec/sources-retrosheet.md) |
| 12 | 일괄 zip(`allevr` 등)과 10년 묶음 zip 의 내용, 시즌 zip 과의 중복 여부 | `baseball.sources.retrosheet` 착수 시 | [sources-retrosheet](spec/sources-retrosheet.md) |
