# 0006 MLB 로 코어·ML 부터 구현

- 상태: Accepted
- 날짜: 2026-12-12

## 맥락

KBO 는 정답지가 없고 수집에 시간이 걸린다. MLB Retrosheet 은 이미 정답 포맷이다.

## 결정

구현 순서는 `baseball.retro` → 적재(`baseball.warehouse`) → Player2Vec·PC Score(`baseball.features`·`learn`·`predict`)를 MLB 데이터로 끝까지 검증한 뒤, KBO 어댑터(`baseball.sources.kbo.collect` → `baseball.sources.kbo.parse`)를 붙인다.

## 결과

- 계약(포맷, 스키마, model package)과 학습 파이프라인이 정답 있는 데이터로 먼저 굳는다.
- KBO 어댑터는 같은 계약을 만족하는지만 확인하면 된다.
- KBO 원문 수집은 오래 걸리므로, 필요하면 `baseball.sources.kbo.collect` 만 앞서 돌려도 된다.

## 검토한 대안

- KBO 수집·파서부터: 정답 없이 파서를 짜게 되어 기각.
- 병렬 진행: 가능하지만 기본 순서는 위와 같다.
