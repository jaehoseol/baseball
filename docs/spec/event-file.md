# 이벤트 파일 서브셋과 KBO 확장

- 상태: **Draft**
- 근거: [0001](../decisions/0001-event-file-as-canonical-format.md), [0002](../decisions/0002-data-scope-kbo-and-mlb.md)

## 기준

정본 포맷은 Retrosheet 이벤트 파일이다. 레코드 종류는 `id`, `version`, `info`, `start`, `sub`, `play`, `com`, `data`.
`baseball.retro` 는 MLB Retrosheet 파일을 수정 없이 읽을 수 있어야 한다.

> 아래 필드 구성은 실제 파일(`2019BOS.EVA`, 2026-12-16)과 대조해 확인했다. Retrosheet 공식 설명 문서(`eventfile.htm`)와의 대조는 아직 하지 않았다.

실제 파일에서 확인한 것:

- 레코드 8종: `id`, `version`, `info`, `start`, `sub`, `play`, `com`, `data`.
- `start,<선수ID>,"<이름>",<팀 0 원정/1 홈>,<타순>,<수비위치>`
- `play,<이닝>,<팀 0/1>,<타자ID>,<카운트>,<투구 시퀀스>,<이벤트>`
- 지명타자제 경기에서 투수의 타순은 0 이다.
- `info` 에 기록원(`oscorer`), 심판, 승·패·세이브 투수 등이 있다.
- 파일 맨 앞에 빈 줄이 있다.

## 사용하는 레코드 (참고)

| 레코드 | 용도 |
|---|---|
| `id` | 경기 ID. `<홈팀3자>YYYYMMDD<N>` ([ids](ids.md)) |
| `info` | 경기 메타데이터(날짜, 팀, 구장 등) |
| `start` / `sub` | 선발 라인업과 교체. 투수 교체 라벨의 원천 |
| `play` | 이닝, 공격팀, 타자, 카운트, 투구 시퀀스, 이벤트 문자열 |
| `data` | 부가 기록 |

## KBO 어댑터가 만들 서브셋

- KBO 중계 텍스트에서 안정적으로 얻을 수 있는 이벤트만 만든다.
- 수비 연쇄(예: 6-4-3)처럼 중계 텍스트에서 항상 얻을 수는 없는 정보는 Retrosheet 문법이 허용하는 최소 형태로 낮추고,
  잃은 정보는 검증 리포트에 기록한다. 허용 범위는 아직 확인하지 않았다. ([open-questions](../open-questions.md))
- 외부 판정기로 Chadwick(`cwevent`)을 병행 사용할 수 있는지는 확인하지 않았다.

## sidecar

이벤트 파일 표준에 없는 정보(투구 상세 등)는 `game_id` 를 키로 한 별도 파일에 둔다.
형식은 미정이다. ([open-questions](../open-questions.md))

## 검증

[kbo-adapter](kbo-adapter.md) 의 검증 항목을 `baseball.retro` 상태 엔진으로 수행한다.
