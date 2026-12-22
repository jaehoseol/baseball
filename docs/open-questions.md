# 미결 항목

결정되면 ADR 또는 스펙으로 옮기고 이 문서에서 지운다.

| # | 항목 | 필요한 시점 | 관련 |
|---|---|---|---|
| 1 | KBO 2009 이전 중계 텍스트(play-by-play)가 사이트에 남아 있는가, 형식은 어떤가 | KBO 어댑터 착수 전 | [0002](decisions/0002-data-scope-kbo-and-mlb.md) |
| 2 | KBO 전용 투구 정보(구종, 구속 등)의 sidecar 형식 | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 3 | KBO 중계에서 얻기 어려운 정보(수비 연쇄, 타구 위치 등)를 `99`·야수 생략으로 낮출 때 각 이벤트별 최소 형태(공식 문서로 규칙은 확인, 이벤트별 목록은 미작성) | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 4 | Chadwick(`cwevent`)은 이 환경에서 설치할 수 없다. 상태 엔진 판정기는 Retrosheet Game Log 로 대신했다. KBO 에는 Game Log 가 없으므로 판정기를 무엇으로 할지(수기 검증 표본 + 엔진 `anomalies`) | KBO 파서 검증 설계 시 | [kbo-adapter](spec/kbo-adapter.md), [state-engine](spec/state-engine.md) |
| 5 | franchise 3자 코드 목록, `person_id` 8자 형식 | `baseball.retro` 착수 시 | [ids](spec/ids.md) |
| 6 | 투수 교체 라벨의 시점 정의 | `baseball.features`·`learn` 착수 시 | [ml](spec/ml.md) |
| 7 | Player2Vec 집계 지표, 최근 N경기 N, 잠재 차원 | `baseball.features`·`learn` 착수 시 | [ml](spec/ml.md) |
| 8 | 학습된 모델 파일의 보관 위치(git 또는 Google Drive). 크기를 보고 정한다 | `baseball.learn` 착수 시 | [0010](decisions/0010-no-server-db-kbo-raw-on-google-drive.md) |
| 9 | `biofile0.csv` 의 키·몸무게는 현재 기준 한 값이다. as-of 방식에서 Player2Vec 입력으로 써도 되는가(시점 누수) | `baseball.features` 착수 시 | [0008](decisions/0008-player2vec-as-of.md) |
| 10 | 기록원(`oscorer`) ID 를 `person` 에 넣을 것인가, 별도로 둘 것인가 | `baseball.warehouse` 착수 시 | [ids](spec/ids.md) |
| 12 | 일괄 zip(`allevr` 등)과 10년 묶음 zip 의 내용, 시즌 zip 과의 중복 여부 | `baseball.sources.retrosheet` 착수 시 | [sources-retrosheet](spec/sources-retrosheet.md) |
| 13 | 공식 설명의 "최대 16종" 레코드 중 나머지 3종이 무엇인가. 정규시즌 이벤트 파일 10개 시즌에는 13종뿐이었다(박스스코어 이벤트 파일, 포스트시즌, 올스타 파일은 확인 전) | `baseball.retro` reader 설계 시 | [event-file](spec/event-file.md) |

| 15 | `DET190708150`, `BRO194707200` 은 총 아웃이 Game Log 와 1 다르다. 이벤트 쪽이 정합해 보이지만 Game Log 오류인지 확인하지 못했다 | 필요해질 때 | [state-engine](spec/state-engine.md) |
| 16 | 흑인 리그 파일(`.EVR`, 2,408경기)에는 Game Log 가 없어 점수·집계를 대조하지 못했다 | 필요해질 때 | [state-engine](spec/state-engine.md) |
| 17 | 원본 데이터 이상 2건(`DET191507051` 의 `NP` 줄 선수 ID, `MIL201304190` 의 `CS2(15).2-1`)을 파서가 어떻게 다룰지. 지금은 `anomalies` 로 보고만 한다 | `baseball.warehouse` 착수 시 | [state-engine](spec/state-engine.md) |