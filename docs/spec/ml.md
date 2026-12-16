# ML: Player2Vec, PC Score, model package

- 상태: **Draft**
- 근거: [0006](../decisions/0006-mlb-first-implementation-order.md), [0007](../decisions/0007-pytorch.md), [0008](../decisions/0008-player2vec-as-of.md)

구현 위치: 피처·집계는 `baseball.features`, 학습은 `baseball.learn`, 예측은 `baseball.predict`.

프레임워크는 PyTorch. 입력은 `event` 테이블뿐이며 데이터 소스(KBO/MLB)를 알 필요가 없다.

## Pitcher2Vec / Batter2Vec

- 투수와 타자를 별도 모델로 분리한다. 개념은 기존과 같다: 선수 기록 집계 → VAE 잠재 벡터.
- 입력은 **as-of 집계**다. 경기 날짜 이전까지의 기록(시즌 누적 + 최근 N경기)만 쓴다.
- 일 단위 증분 누적 통계(`player_daily_stat`)에서 벡터를 뽑는다.
- 저장: `embedding(person_id, kind, as_of_date, version, vec)`.
- 잠재 차원, N, 집계 지표 목록은 미정이다. (기존은 17차원이었다. 초기값으로만 참고한다.)

## PC Score

- 투수 교체 확률. 라벨은 `sub` 레코드의 투수 교체에서 파생하며 정의는 한 곳에서만 둔다.
- 교체 시점의 정의(타석 사이, 타석 도중 등)는 구현 전에 정한다. ([open-questions](../open-questions.md))
- 입력: 상황 + 투수/타자 임베딩. 모델 구조는 미정이다. (기존은 LSTM 기반)

## model package

학습과 서빙을 분리하는 계약이다.

- 가중치
- 피처 명세
- 정규화 통계
- 코드 해시/버전

서빙은 model package 만 읽고 `prediction` 에 쓴다. 학습과 서빙에서 정규화가 어긋나지 않도록 정규화 규칙은 피처 명세에 명시한다.

## 평가

- 시즌 단위 시간순 분할.
- 임베딩도 학습 구간 이전 데이터로만 만든다.

## WP / RE / LI

신경망 없이 `event` 테이블의 경험적 표(예: RE24)로 충분한지 먼저 확인한다. 필요할 때만 모델을 얹는다.
