# 설계 문서 지도

이 문서는 **구조 문서**다. 문서가 어디에 있고 어떤 규칙으로 관리되는지만 적는다.
내용(결정, 스펙)은 아래 문서에 있고, 이 문서는 거의 바뀌지 않는다.

## 목적

KBO 중계 텍스트와 MLB Retrosheet 공개 데이터를 **하나의 범용 포맷(Retrosheet 이벤트 파일)** 으로 모으고,
그 위에서 Pitcher2Vec / Batter2Vec 과 PC Score 를 학습·예측한다.
KBO 에 대한 지식은 KBO 어댑터 두 패키지 안에만 둔다.

## 패키지 지도

단일 네임스페이스 `baseball` 아래에 역할 이름으로 둔다. ([0009](decisions/0009-single-namespace-and-role-names.md))

| 패키지 | 책임 | KBO 지식 |
|---|---|---|
| `baseball.retro` | 이벤트 파일 reader/writer/validator, 게임 상태 엔진, ID 규약 | 없음 |
| `baseball.warehouse` | 이벤트 파일 → Parquet/DuckDB 적재, 스키마, 조회 계층 | 없음 |
| `baseball.features` | as-of 집계, 피처 명세. 학습과 서빙이 같은 코드를 쓴다 | 없음 |
| `baseball.model` | 신경망 정의와 불러오기, 예상 실점, PC Score. 학습과 예측이 함께 쓴다 | 없음 |
| `baseball.learn` | Pitcher2Vec/Batter2Vec, PC Score 학습 → model package | 없음 |
| `baseball.predict` | model package → prediction | 없음 |
| `baseball.sources.retrosheet` | MLB Retrosheet 가져오기(이미 목표 포맷이라 parse 없음) | 없음 |
| `baseball.sources.kbo.collect` | koreabaseball.com 수집 → 불변 raw 저장소, 작업 상태 큐 | 있음 |
| `baseball.sources.kbo.parse` | raw → Retrosheet 이벤트 파일 + 검증 리포트 | 있음 |

KBO 공유 상수·매핑(팀 코드, 선수 코드 등)은 `baseball.sources.kbo` 바로 아래에 둔다.

## 의존성 규칙

```
retro  <-  warehouse  <-  features  <-  model  <-  learn
                                               <-  predict
retro  <-  sources.*          (sources 는 warehouse·features·model·learn·predict 를 모른다)

sources.kbo.collect --(raw 파일)--> sources.kbo.parse --(이벤트 파일)--> warehouse
```

- 화살표 반대편(아래 층)만 import 한다. 형제 패키지의 내부는 import 하지 않는다.
- 패키지 사이의 계약은 **파일 포맷과 테이블 스키마** 뿐이다. 프로세스 내 전역 객체 공유는 하지 않는다.
- `baseball.sources` 밖에는 `kbo` 라는 이름이 나오지 않는다. 리그 이름도 소스가 이벤트 파일 옆의 `leagues.json` 으로, 리그의 규칙은 `rules.json` 으로 알려 준다.
- `core`, `common`, `utils` 같은 잡동사니 패키지를 만들지 않는다.
- 규칙은 `tests/test_architecture.py` 가 강제한다. 새 패키지는 그 파일에 규칙을 선언해야 테스트가 통과한다.
  (import-linter 는 아직 없는 모듈이 계약에 있으면 오류를 내서, 패키지를 하나씩 쌓는 지금 방식에 맞지 않아 쓰지 않는다.)

## 문서 지도

| 위치 | 성격 | 변경 방식 |
|---|---|---|
| `docs/README.md` | 구조 문서 (이 문서) | 새 문서가 생길 때 한 줄 추가 |
| `docs/decisions/` | 결정 기록(ADR). 한 결정에 한 파일 | **수정하지 않는다.** 바뀌면 새 ADR 을 추가하고 이전 것을 `Superseded` 로 표시. 일부만 바뀌면 이전 것의 상태 줄에 어느 부분을 무엇이 대체하는지 적는다 |
| `docs/spec/` | 스펙. 구현하면서 계속 바뀜 | 자유롭게 수정. 상태(`Draft`/`Stable`)를 문서 상단에 표시 |
| `docs/open-questions.md` | 아직 정하지 않은 것 | 결정되면 ADR/스펙으로 옮기고 여기서 지운다 |

각 스펙은 근거가 되는 ADR 을 링크한다.

### 결정 기록

- [0001 이벤트 파일을 기준 포맷으로](decisions/0001-event-file-as-canonical-format.md)
- [0002 데이터 범위: KBO 와 MLB](decisions/0002-data-scope-kbo-and-mlb.md)
- [0003 정본은 파일, 분석은 Parquet/DuckDB](decisions/0003-files-canonical-parquet-duckdb.md)
- [0004 새 저장소에서 시작](decisions/0004-new-repository.md)
- [0005 기존 데이터 없음, KBO 원문 재수집](decisions/0005-no-legacy-data-recrawl.md)
- [0006 MLB 로 코어·ML 부터 구현](decisions/0006-mlb-first-implementation-order.md)
- [0007 PyTorch](decisions/0007-pytorch.md)
- [0008 Player2Vec 은 as-of 방식](decisions/0008-player2vec-as-of.md)
- [0009 단일 네임스페이스와 역할 이름](decisions/0009-single-namespace-and-role-names.md)
- [0010 서버 DB 없음, KBO raw 는 Google Drive](decisions/0010-no-server-db-kbo-raw-on-google-drive.md)
- [0011 선수 ID 는 리그 접두어로 구분](decisions/0011-person-id-by-league-prefix.md)
- [0012 투수 교체 라벨의 정의](decisions/0012-pitching-change-label.md)
- [0013 시대는 직전 시즌의 투수 운용 지표로](decisions/0013-era-as-pitcher-usage.md)
- [0014 Player2Vec 의 입력](decisions/0014-player2vec-inputs.md)
- [0015 Player2Vec 은 8차원 VAE](decisions/0015-player2vec-vae-8.md)
- [0016 as-of 기록: 1년 반감기와 리그 평균 보정](decisions/0016-asof-record-decay-and-shrinkage.md)
- [0017 as-of 의 기준은 날짜가 아니라 경기](decisions/0017-asof-is-per-game.md)
- [0018 평가는 2015년까지 학습, 2016년 이후 시험](decisions/0018-evaluation-split.md)
- [0019 PC Score 는 "바꾸면 얼마나 유리한가"](decisions/0019-pc-score-is-the-benefit-of-a-change.md)
- [0020 현재 투수의 위험과 대안 투수의 위험을 함께 보여 준다](decisions/0020-show-both-risks.md)
- [0021 타석 결과는 공식을 출발점으로 신경망이 보정해 예측한다](decisions/0021-matchup-model.md)
- [0022 위험은 이닝의 예상 실점으로, 최종 PC Score 는 승리 확률로](decisions/0022-runs-then-win-probability.md)
- [0023 대안 투수는 최근 10일 안에 그 팀에서 주로 구원으로 던진 투수](decisions/0023-available-relievers.md)
- [0024 PC Score 는 대안 투수들의 평균과 비교 (0027 이 대체)](decisions/0024-compare-with-the-average-alternative.md)
- [0025 승리 확률은 이닝별 득점 분포로 계산한 표에서](decisions/0025-win-probability-table.md)
- [0026 PC Score 는 불펜을 일찍 쓰는 비용을 뺀다](decisions/0026-cost-of-using-the-bullpen.md)
- [0027 PC Score 는 비용을 뺀 가장 좋은 대안과 비교](decisions/0027-compare-with-the-best-alternative.md)
- [0028 교체 신호의 기준값을 두지 않는다](decisions/0028-no-signal-threshold.md)
- [0029 PC Score 는 다음 며칠의 비용도 뺀다](decisions/0029-cost-of-the-next-days.md)
- [0030 감독 기준점은 상황과 최근 기용을 순서대로 읽는 LSTM 이다](decisions/0030-manager-reference-model.md)
- [0031 리그마다 다른 규칙은 소스가 알려 주고, 켜고 끌 수 있다](decisions/0031-league-rules-as-options.md)
- [0032 두 투수의 예측 차이는 0.75배로 줄인다](decisions/0032-scale-predicted-differences.md)
- [0033 던질 수 있을 가능성이 절반이 안 되는 투수는 대안에서 뺀다](decisions/0033-pitchers-who-need-rest.md)
- [0034 학습한 모델은 git 의 `models/` 에 둔다](decisions/0034-models-in-git.md)
- [0035 실사용 모델은 가진 시즌을 모두 배우고, 시험용 모델을 따로 둔다](decisions/0035-production-and-test-models.md)
- [0036 투구 수는 타석 결과 예측에 넣지 않는다](decisions/0036-no-pitch-count.md)
- [0037 뒤 이닝의 비용: 누가 맡는지는 기록대로, 현재 투수는 다음 이닝에도 바꿀 수 있다](decisions/0037-who-covers-the-later-innings.md)
- [0038 뒤 이닝의 실점은 아홉 명이 각각 먼저 치는 경우의 평균으로 계산한다](decisions/0038-later-innings-any-leadoff.md)
- [0039 예측 모듈은 손으로 넣은 상황 하나에서 시작한다](decisions/0039-predict-one-situation.md)
- [0040 마지막 등판이 다른 팀이었던 투수는 불펜 목록에서 뺀다](decisions/0040-pitchers-who-left-the-team.md)

### 스펙

- [event-file](spec/event-file.md) 이벤트 파일 서브셋과 KBO 확장
- [game-tables](spec/game-tables.md) 경기 데이터 입력 양식(CSV 5개)과 예시
- [ids](spec/ids.md) person_id, game_id, franchise / team_season
- [schema](spec/schema.md) 웨어하우스 테이블, 빌드, 검증 결과
- [state-engine](spec/state-engine.md) 상태 엔진 규칙, Game Log 대조 결과
- [sources-retrosheet](spec/sources-retrosheet.md) MLB Retrosheet 가져오기, 파일 위치·규칙·제약
- [kbo-adapter](spec/kbo-adapter.md) raw 저장소, 작업 상태 큐, 파서 검증
- [predict](spec/predict.md) 예측 모듈의 쓰는 법·입력·출력·준비 자료
- [ml](spec/ml.md) Player2Vec, PC Score 라벨, model package

## 용어

- **이벤트 파일**: Retrosheet play-by-play 텍스트(`.EVN`/`.EVA`). 레코드 종류는 `id`, `version`, `info`, `start`, `sub`, `play`, `com`, `data`.
- **PC Score**: 투수 교체(Pitching Change) 확률.
- **as-of**: 특정 경기 날짜 이전까지의 기록만 사용한다는 뜻.
- **raw**: 수집한 원문(HTML 등). 수집 후 변경하지 않는다.
- **sidecar**: 이벤트 파일 표준에 없는 정보를 game_id 기준으로 따로 저장한 파일.
