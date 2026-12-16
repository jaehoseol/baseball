# KBO 어댑터: raw 저장소, 작업 상태 큐, 파서 검증

- 상태: **Draft**
- 근거: [0005](../decisions/0005-no-legacy-data-recrawl.md), [0006](../decisions/0006-mlb-first-implementation-order.md)

KBO 에 대한 지식은 `baseball.sources.kbo` 아래 `collect` 와 `parse` 두 하위 패키지에만 둔다.

## baseball.sources.kbo.collect

- 수집 대상: 일정, 중계 텍스트, 라인스코어, 라인업/엔트리, 선수 정보.
- 파싱은 하지 않는다. 산출물은 **불변 raw 저장소**다.
  - 경로 규약 예: `source/game_id/종류/수집시각.html` (확정 전)
  - 파일 해시와 수집 메타데이터를 manifest 로 남긴다.
- 덮어쓰는 캐시는 쓰지 않는다. 파서가 바뀌면 raw 에서 다시 처리한다.

## 작업 상태 큐

작업 상태를 불리언 플래그로 두지 않고 테이블로 둔다.

`(game_id, stage, status, parser_version, fail_reason, attempts)`

- 실패는 사유와 함께 기록한다.
- `parser_version` 이 올라가면 실패한 경기가 재시도 대상이 된다. 영구 제외 목록은 두지 않는다.

> 기존 시스템은 파싱에 실패한 게임을 CSV 에 기록해 영구 제외했고, 2021-08 이후 실패 189건이 이 목록에 묶여 있었다. 같은 구조를 만들지 않는다.

## baseball.sources.kbo.parse

- 입력: raw 한 건. 출력: 이벤트 파일 한 건과 검증 리포트. 순수 함수로 만든다.
- 기존 `ai_coach` 의 casthandler 는 규칙 추출용 레퍼런스로만 쓴다.

## 검증 (`baseball.retro` 상태 엔진으로 재생)

- 하프이닝마다 아웃 3개
- 주자 이동의 일관성
- 라인업과 교체의 일관성
- 최종 점수와 라인스코어 일치
- 소량의 사람 검수 샘플(보조 정답지)

## 미확인

- Chadwick 으로 이벤트 파일 문법을 외부 검증할 수 있는지
- KBO 2009 이전 중계 텍스트의 존재 여부와 형식
  ([open-questions](../open-questions.md))
