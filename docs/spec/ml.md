# ML: Player2Vec, PC Score, model package

- 상태: **Draft**
- 근거: [0006](../decisions/0006-mlb-first-implementation-order.md), [0007](../decisions/0007-pytorch.md), [0008](../decisions/0008-player2vec-as-of.md), [0012](../decisions/0012-pitching-change-label.md)~[0023](../decisions/0023-available-relievers.md)

구현 위치: 피처·집계는 `baseball.features`, 학습은 `baseball.learn`, 예측은 `baseball.predict`.

프레임워크는 PyTorch. 입력은 웨어하우스의 테이블뿐이며 데이터 소스(KBO/MLB)를 알 필요가 없다.

## Pitcher2Vec / Batter2Vec

- 투수와 타자를 별도 모델로 분리한다. 개념은 기존과 같다: 선수 기록 집계 → VAE 잠재 벡터.
- 입력은 **as-of 기록**이다. 경기 이전의 통산 기록을 1년 반감기로 줄여 더하고 리그 평균 쪽으로 보정한다. ([0016](../decisions/0016-asof-record-decay-and-shrinkage.md))
  구현: `baseball.features.create_asof_records`. 표 `batter_asof`, `pitcher_asof`(선수-경기마다 한 행, `weight` 는 줄여 더한 타석 수).
- 벡터를 저장할 때의 키는 `(kind, season, game_id, person_id, 모델 버전)` 이다. ([0017](../decisions/0017-asof-is-per-game.md))
- 입력 항목: 타석 결과 비율 8개, 구수 지표 3개, 구수 기록 유무 1개. ([0014](../decisions/0014-player2vec-inputs.md))
  계산은 `baseball.features` 의 `create_player_game_records`(경기별 횟수)와 `record_features`(횟수 합 → 비율) 한 곳에 둔다.
- 모델: 8차원 VAE. ([0015](../decisions/0015-player2vec-vae-8.md)) 학습: `python -m baseball.learn.player2vec data/warehouse data/models --last-season 2015`(평가용)

## PC Score

지금 투수를 바꾸면 그대로 둘 때보다 얼마나 유리한가. ([0019](../decisions/0019-pc-score-is-the-benefit-of-a-change.md))
현재 투수와 대안 투수의 위험을 함께 보여 준다. ([0020](../decisions/0020-show-both-risks.md))

1. 타석 결과 예측: 구현됨. ([0021](../decisions/0021-matchup-model.md)) 입력은 `baseball.features.create_matchups`·`load_matchups`, 학습은
   `python -m baseball.learn.matchup data/warehouse data/models --last-season 2015`(같은 시즌까지 학습한 두 벡터가 먼저 있어야 한다. 약 1분 40초).
2. 실점 예측: 구현됨. ([0022](../decisions/0022-runs-then-win-probability.md)) `baseball.features.load_innings`·`run_transitions`,
   `baseball.learn.runs.run_distribution`. 0점부터 10점 이상까지의 확률을 준다.
3. 두 투수의 비교: 대안 투수의 목록(`create_bullpen`, `load_alternatives`)과 각자의 예상 실점(`replace_pitcher`)까지 구현됨.
   ([0023](../decisions/0023-available-relievers.md)) 비용(5번)을 뺀 가장 좋은 대안과 비교한다. ([0027](../decisions/0027-compare-with-the-best-alternative.md))
4. 승리 확률로 변환: 구현됨. ([0025](../decisions/0025-win-probability-table.md)) `baseball.features.win_tables`.
5. 불펜을 일찍 쓰는 비용: 구현됨. ([0026](../decisions/0026-cost-of-using-the-bullpen.md))
6. 다음 며칠의 비용: 구현됨. ([0029](../decisions/0029-cost-of-the-next-days.md))
   1~6을 이은 것이 `baseball.learn.pc_score.pc_score` 다.

### 실제 결과로 검증 (2026-12-24)

아래 숫자는 불펜 비용을 넣기 전, 대안의 평균과 비교한 PC Score 로 잰 것이다. 이번 이닝의 결과만 본다.
지금 정의로 잰 결과는 [0027](../decisions/0027-compare-with-the-best-alternative.md) 에 있다.

감독이 투수를 바꾼 순간과 같은 수의 그대로 둔 순간을 모아 이닝 끝까지의 실제 실점을 봤다(`scripts/check_outcomes.py`, 경기의 40%).
실점을 PC Score 와 같은 표로 승리 확률로 바꾸고, 같은 아웃·주자의 평균과의 차이를 잰다. 괄호는 95% 구간이다.

| 예측한 차이가 실제로 나타난 비율(1이면 정확, 0이면 쓸모없음) | 2011~2015 | 2016~2026 |
|---|---:|---:|
| 그대로 던진 투수의 실점 | 0.69 (±0.15) | 0.85 (±0.12) |
| 올라온 투수의 실점 | 0.64 (±0.15) | 0.77 (±0.12) |
| 바꿨을 때의 이득(PC Score) | 0.34 (±0.31) | **0.64 (±0.27)** |

2016~2026년(119,116시점, 교체 59,560번)의 승리 확률, 평균과의 차이(%p):

| PC Score | 그대로 둠 | 바꿈 | 바꿈 − 그대로 둠 |
|---|---:|---:|---:|
| 가장 낮은 10% (평균 −0.98) | +1.24 | +0.57 | **−0.66 (±0.55)** |
| 가운데 (−0.03) | +0.16 | +0.07 | −0.08 (±0.24) |
| 가장 높은 10% (평균 +0.99) | −0.77 | +0.43 | **+1.21 (±0.48)** |

- 방향은 맞다. PC Score 가 높으면 바꾼 쪽이, 낮으면 그대로 둔 쪽이 나았다.
- 크기는 과장되어 있다. 타석 단위에서 투수의 영향은 거의 맞으므로(2011~2015년 0.95 ±0.07) 이닝으로 이을 때 커진다. 이유는 가리지 못했다.
  투수가 타석에 서지 않는 경기에서도 같아 대타 때문은 아니다. 도중에 투수가 또 바뀌는 것도 비율을 낮추지만 그 몫은 재지 않았다.
- 상대한 타자 수, 이미 준 점수, 이닝에 따라 예측이 따로 어긋나는 곳은 보이지 않았다.
- **실험이 아니다.** 감독은 부상처럼 기록에 없는 이유로도 바꾸므로 두 묶음이 완전히 같은 상황은 아니다.

### 교체 신호의 기준값 (2026-12-24)

기준값은 두지 않기로 했다. ([0028](../decisions/0028-no-signal-threshold.md)) 아래는 그 근거가 된 비교로, 다음 며칠의 비용을 넣기 전의 값이다.

PC Score 가 기준을 넘는 순간마다 바꿨을 때의 승리 확률 이득의 합(100시점당 %p, 뒤 이닝의 예측 비용을 뺌, `scripts/check_outcomes.py`).
시점마다 따로 더한 값이라 기준끼리 비교하는 데만 쓴다. 괄호는 95% 구간이다.

| 기준(%p) | 켜지는 비율 2011~15 | 이득의 합 | 켜지는 비율 2016~26 | 이득의 합 |
|---|---:|---:|---:|---:|
| 0 | 65% | 20.9 (±12.9) | 66% | 19.3 (±8.4) |
| 0.2 | 43% | 21.4 (±12.2) | 38% | 16.7 (±7.5) |
| 0.5 | 27% | 17.8 (±10.9) | 21% | 13.6 (±6.4) |
| 1.0 | 14% | 14.4 (±8.4) | 9% | 7.0 (±4.7) |
| 1.5 | 7% | 12.0 (±6.3) | 4% | 4.1 (±3.5) |
| 2.0 | 4% | 5.4 (±5.0) | 2% | 2.6 (±2.5) |

- 뾰족한 최적값은 없다. 합은 0 ~ 0.2에서 가장 크고 기준을 올릴수록 줄어든다. 2016~2026년에 0과 1.0의 차이는 12.3 (±7.0)이다.
- 6~9회만 보면 어느 두 기준의 차이도 오차 범위 안이다.
- 기준을 올리는 것은 계산에 없는 비용(내일 경기, 투수의 피로)을 어림으로 넣는 일이다. 신호 한 번의 이득은 0에서 0.3, 0.5에서 0.6, 1.0에서 0.8이다(2016~2026).

### 내일 경기의 비용 (2026-12-24)

PC Score 에 넣었다. ([0029](../decisions/0029-cost-of-the-next-days.md)) 대안 투수([0023](../decisions/0023-available-relievers.md))가 던진 뒤 나흘 동안 얼마나 덜 던지는지 쟀다
(`scripts/check_rest.py`, 5~8월).

| | 2011~2015 | 2016~2025 |
|---|---:|---:|
| 어제 쉰 투수가 오늘 던질 비율 | 39.9% | 36.9% |
| 어제 4~5명을 상대한 투수 | 25.8% | 22.3% |
| 어제 6~8명을 상대한 투수 | 13.8% | 11.5% |
| 어제 9명 이상을 상대한 투수 | 2.6% | 1.5% |
| 오늘 타자 1명당 이후 나흘 동안 덜 상대하는 타자 | 0.40 (±0.02) | 0.46 (±0.02) |

- 연투한 날의 성적은 자기 기록과 차이가 없다. 다만 감독이 던질 만한 투수만 올린 결과라, 피로가 없다는 뜻은 아니다.
- 오늘 4명을 상대하는 비용의 추정: 불펜에서 가장 좋은 4분의 1은 약 0.4%p, 가장 못한 4분의 1은 0.05%p 이하다.
  덜 던진 만큼 불펜에서 가장 못한 투수가 맡고, 1점이 이길 확률 10%p 라고 본 값이다.

### 한 경기에 적용 (2026-12-24)

`python scripts/show_game.py data/warehouse data/models NYN201804160` 은 한 경기를 타석별로 보여 준다(그 시즌보다 앞까지만 학습한 모델이 필요하다. 약 1분).
2018-04-16 워싱턴 8 - 6 메츠에서 드러난 점:

- 처음에는 1회부터 마무리 투수를 가장 좋은 대안으로 꼽았다. 비용을 넣은 뒤([0026](../decisions/0026-cost-of-using-the-bullpen.md))
  메츠의 1회는 −5.8 ~ −4.8%p 가 됐다. 워싱턴이 1점 앞선 8회말에는 마무리 두리틀이 아니라 매드슨을 권하고(+1.3 대 0.0),
  9회말을 앞두고는 두리틀을 권한다(+5.7).
- 투구 수는 입력에 없다. 상대한 타자 수만 안다.
- 최근 10일 안에 던지지 않은 투수(A.J. Cole)는 대안에 없었다.

## 감독 기준점

과거 감독들이라면 지금 바꿨을 확률. PC Score 와 비교하는 기준이다.

- 라벨은 "같은 팀의 다음 수비 타석을 다른 투수가 끝내는가"다. ([0012](../decisions/0012-pitching-change-label.md))
- 구현: `baseball.features.create_pitching_change_label`. 뷰 `pitching_change_label(season, game_id, event_seq, pitcher_id, replaced)`.
- MLB 1907~2026: 타석 15,833,310개 중 라벨 15,418,958개, "예" 777,857개(5.0%).
  "예"의 비율은 1910년대 1.6%, 1980년대 4.6%, 2020년대 9.0%로 시대에 따라 크게 다르다.
- 전 시즌을 학습하고, 시대는 같은 리그 직전 시즌의 투수 운용 지표로 알려 준다. ([0013](../decisions/0013-era-as-pitcher-usage.md))
  구현: `baseball.features.create_pitcher_usage`. 뷰 `pitcher_usage(season, league, change_rate, starter_batters, pitchers_per_game)`.
- 상황 입력: `baseball.features.create_pitching_situation`. 테이블 `pitching_situation`.
  타석이 **끝난 순간**에 아는 것만 담는다. 이닝 사이에 난 점수나 그 뒤에 나온 대타는 들어가지 않는다. 다음 타자는 라인업 순서로 정한다.
  라인업에 있었지만 타석에 서지 못한 타자도 as-of 기록을 갖는다. 기록이 비면 대타가 나온다는 사실이 새기 때문이다.
- 모델: LSTM(128), 입력은 상황 + 운용 지표 + 최근 기용 + 좌우 손잡이. ([0030](../decisions/0030-manager-reference-model.md))
  구현: `python -m baseball.learn.manager WAREHOUSE MODELS --last-season 2015`. 입력은 `baseball.features.manager`.

### 시험 (2026-12-25)

2015년까지 학습하고 2016~2026년 1,854,849타석으로 쟀다(`scripts/check_manager.py`). log loss 0.1419(항상 평균이면 0.3016), AUC 0.953.

| 예측 | 0~1% | 3~10% | 10~20% | 30~40% | 50~60% | 70~80% | 90~100% |
|---|---:|---:|---:|---:|---:|---:|---:|
| 평균 예측 | 0.2% | 5.7% | 14.3% | 34.8% | 54.9% | 75.1% | 93.6% |
| 실제로 바꾼 비율 | 0.3% | 5.9% | 14.3% | 32.8% | 51.3% | 71.4% | 93.0% |

### 입력과 모델 비교 (2026-12-23)

2010년까지(경기의 20%) 학습하고 2011~2015년(경기의 50%, 455,655타석)으로 쟀다. 2016년 이후는 보지 않았다.
log loss, 낮을수록 좋다. 항상 평균 비율로 답하면 0.2803. 신경망은 난수 2개의 결과이고, 하나만 적힌 것은 1회다.

| 입력 | LightGBM | MLP(128, 64) | LSTM(128) |
|---|---:|---:|---:|
| 상황 + 운용 지표 | 0.1407 | 0.1423 | 0.1389 |
| + 투수/타자 벡터 | 0.1420 | 0.1445, 0.1449 | |
| + 최근 기용 + 좌우 손잡이 | | 0.1290, 0.1288 | **0.1244, 0.1245** |
| + 넷 다 | 0.1280 | 0.1315, 0.1317 | 0.1253, 0.1249 |

- 최근 기용: 투수의 직전 10경기 평균 상대 타자 수, 선발 비율, 마지막 등판 후 지난 날(최대 30).
- LightGBM 에서 최근 기용만 더하면 0.1345, 벡터에 손잡이를 더하면 0.1335(벡터만 0.1420).
- 투수/타자 벡터는 세 모델 모두에서 오차를 줄이지 못했다.
- 기존 크기의 LSTM(512 → 256)은 재지 않았다.

## model package

학습과 서빙을 분리하는 계약이다.

- 가중치
- 피처 명세
- 정규화 통계
- 코드 해시/버전

서빙은 model package 만 읽고 `prediction` 에 쓴다. 학습과 서빙에서 정규화가 어긋나지 않도록 정규화 규칙은 피처 명세에 명시한다.

## 평가

- 2015년까지 학습하고 2016년 이후로 시험한다. Player2Vec 과 보정 크기에도 같은 경계를 적용한다. ([0018](../decisions/0018-evaluation-split.md))

## WP / RE / LI

WP 는 신경망 없이 득점 분포로 계산한 표를 쓴다. ([0025](../decisions/0025-win-probability-table.md)) RE 와 LI 는 미정이다.
