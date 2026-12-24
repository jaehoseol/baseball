# 미결 항목

결정되면 ADR 또는 스펙으로 옮기고 이 문서에서 지운다.

| # | 항목 | 필요한 시점 | 관련 |
|---|---|---|---|
| 1 | KBO 2009 이전 중계 텍스트(play-by-play)가 사이트에 남아 있는가, 형식은 어떤가 | KBO 어댑터 착수 전 | [0002](decisions/0002-data-scope-kbo-and-mlb.md) |
| 2 | KBO 전용 투구 정보(구종, 구속 등)의 sidecar 형식 | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 3 | KBO 중계에서 얻기 어려운 정보(수비 연쇄, 타구 위치 등)를 `99`·야수 생략으로 낮출 때 각 이벤트별 최소 형태(공식 문서로 규칙은 확인, 이벤트별 목록은 미작성) | `baseball.sources.kbo.parse` 설계 시 | [event-file](spec/event-file.md) |
| 4 | Chadwick(`cwevent`)은 이 환경에서 설치할 수 없다. 상태 엔진 판정기는 Retrosheet Game Log 로 대신했다. KBO 에는 Game Log 가 없으므로 판정기를 무엇으로 할지(수기 검증 표본 + 엔진 `anomalies`) | KBO 파서 검증 설계 시 | [kbo-adapter](spec/kbo-adapter.md), [state-engine](spec/state-engine.md) |
| 5 | KBO 구단의 3자 코드 목록. KBO 선수 코드가 전부 5자리인지(확인한 77개는 모두 5자리) | KBO 어댑터 착수 시 | [ids](spec/ids.md) |
| 8 | 학습된 모델 파일의 보관 위치(git 또는 Google Drive). Player2Vec 은 모델당 32KB 다. PC Score 의 크기를 보고 정한다 | PC Score 학습 시 | [0010](decisions/0010-no-server-db-kbo-raw-on-google-drive.md) |
| 12 | 일괄 zip(`allevr` 등)과 10년 묶음 zip 의 내용, 시즌 zip 과의 중복 여부 | `baseball.sources.retrosheet` 착수 시 | [sources-retrosheet](spec/sources-retrosheet.md) |
| 13 | 공식 설명의 "최대 16종" 레코드 중 나머지 3종이 무엇인가. 정규시즌 이벤트 파일 10개 시즌에는 13종뿐이었다(박스스코어 이벤트 파일, 포스트시즌, 올스타 파일은 확인 전) | `baseball.retro` reader 설계 시 | [event-file](spec/event-file.md) |
| 15 | `DET190708150`, `BRO194707200` 은 총 아웃이 Game Log 와 1 다르다. `BRO194707200` 은 원정팀 AB 도 1 다르다(31 대 30). 이벤트 쪽이 정합해 보이지만 Game Log 오류인지 확인하지 못했다 | 필요해질 때 | [state-engine](spec/state-engine.md) |
| 16 | 흑인 리그 파일(`.EVR`, 2,408경기)에는 Game Log 가 없어 점수·집계를 대조하지 못했다 | 필요해질 때 | [state-engine](spec/state-engine.md) |
| 17 | MLB 와 KBO 를 한 웨어하우스에 담을지, 따로 둘지. 지금 빌드는 이벤트 디렉터리 하나만 읽고 시즌마다 한 파일을 쓰므로 같은 시즌의 두 소스를 함께 담지 못한다. 함께 담으면 KBO 구단 코드가 Retrosheet 팀 코드와 겹치지 않아야 한다 | KBO 어댑터 착수 시 | [schema](spec/schema.md), [ids](spec/ids.md) |
| 18 | KBO 데이터를 어디서 정당하게 얻을 것인가. koreabaseball.com 은 사전 동의 없는 자동 수집과 2차 가공을 금지한다. [0005](decisions/0005-no-legacy-data-recrawl.md) 의 재수집은 이 문제가 풀릴 때까지 보류한다 | KBO 어댑터 착수 전 | [kbo-adapter](spec/kbo-adapter.md) |
| 19 | PC Score 를 대안의 평균([0024](decisions/0024-compare-with-the-average-alternative.md))으로 둘지, 비용을 뺀 가장 좋은 대안으로 바꿀지. PC Score 의 크기가 실제보다 큰 것을 보정할지(방향은 실제 결과와 맞았다) | PC Score 를 화면에 보여 주기 전 | [0019](decisions/0019-pc-score-is-the-benefit-of-a-change.md) |
