# 소스: Retrosheet (`baseball.sources.retrosheet`)

- 상태: **Draft** (아래 "확인한 사실"은 2026-12-16 에 페이지와 실제 파일로 확인한 것)
- 근거: [0002](../decisions/0002-data-scope-kbo-and-mlb.md), [0006](../decisions/0006-mlb-first-implementation-order.md)

MLB 데이터는 이미 목표 포맷이므로 이 패키지는 **가져오기(fetch)와 목록 관리**만 하고 parse 는 없다.
가져올 때 확장자별 리그 이름을 `data/events/retrosheet/leagues.json` 에, 리그별 규칙과 적용 시즌을 `rules.json` 에 함께 쓴다. ([0031](../decisions/0031-league-rules-as-options.md))

## 이벤트 파일 (https://www.retrosheet.org/game.htm)

| 종류 | URL 규칙 | 비고 |
|---|---|---|
| 정규시즌 | `https://www.retrosheet.org/events/<연도>eve.zip` | 1907~2026 모두 받아서 확인(2026-12-22). 우리 정본 대상 |
| 정규시즌 10년 묶음 | `.../events/<연대>seve.zip` | 예: `1910seve.zip` |
| 포스트시즌 | `.../events/<연도>post.zip` | |
| 올스타 | `.../events/<연도>as.zip` | |
| 박스스코어 기반 | `.../events/<연도>box.zip`, `<연도>sbox.zip` | 플레이 단위 이벤트 아님. 1907 이전은 이것뿐 |
| 일괄 | `allevr.zip`, `allebr.zip`, `allebe.zip`, `allpost.zip`, `allas.zip` | 내용 **미확인** |

- 2019 시즌 `2019eve.zip`: 2.59MB, 63개 파일, 압축 해제 12.5MB.
  - 팀별 이벤트 파일 `2019BOS.EVA` 등. 확장자는 `EVA`/`EVN`/`EVF`/`EVR` = 아메리칸/내셔널/페더럴/니그로 리그 경기다. ([event-file](event-file.md))
  - 팀별 로스터 `BOS2019.ROS`, 팀 목록 `TEAM2019`.
- `2019BOS.EVA`: 81경기(`id` 레코드 81개), 14,053줄, 431,251바이트. 모든 줄이 CRLF(`\r\n`)로 끝나고 파일 끝도 CRLF 다. 왕복 변환에서 바이트 그대로 보존해야 한다.
  (처음 문서에 "맨 앞 빈 줄"이라고 썼으나 틀렸다. 출력에 끼어든 빈 줄을 파일 내용으로 착각한 것이다.)

### 시즌별 경기 수 (표본, 공식 일정과 대조하지 않음)

| 연도 | 팀 파일 | 경기 수 |
|---|---|---|
| 2019 | 30 | 2,429 |
| 2020 | 30 | 898 |
| 2022 | 30 | 2,430 |
| 2024 | 30 | 2,429 |

2020 은 60경기 시즌(30팀 × 60 ÷ 2 = 900)보다 2경기 적고, 2019·2024 는 일정(2,430)보다 1경기 적다. 각 시즌의 Game Log 행 수와 이벤트 경기 수는 같으므로 이벤트 파일이 빼먹은 것은 아니다. 왜 일정보다 적은지는 확인하지 못했다. ([state-engine](state-engine.md))
1927, 1950 의 시즌 zip 에는 `.EVR`(니그로리그) 파일이 함께 들어 있다.

### 데이터 제약

- 1907 이전 시즌은 플레이 단위 이벤트가 없다.
- 1969 이전 시즌은 시즌마다 몇 경기씩 누락되어 있다(Retrosheet 의 Most Wanted List). 상태 엔진 검증에서 "누락 경기"는 오류와 구분한다.

## 선수·팀·구장 정보 (https://www.retrosheet.org/biofile.htm)

사용할 파일: `https://www.retrosheet.org/downloads/biodata.zip` (1.5MB, 7개 파일).

| 파일 | 내용 |
|---|---|
| `biofile0.csv` | 사람 한 명당 32필드(Retrosheet ID, 이름, 생년월일, 사망 정보, 선수·코치·감독·심판별 데뷔/마지막 경기일, `bats`, `throws`, 키(인치), 몸무게(파운드), `HOF` 등). 27,353명 |
| `teams0.csv` | `team, city, nickname, first_g, last_g` (178행) |
| `ballparks0.csv` | `site, name, city, state, first_g, last_g` (521행) |
| `managers0.csv`, `coaches0.csv`, `umpires0.csv`, `relatives.csv` | 감독, 코치, 심판, 가족 관계 |

- 이전 링크 `https://www.retrosheet.org/biofile.zip` (2.85MB)에는 `biofile.csv`(구형 포맷), `biofile0.csv`, `coaches.csv`, `relatives.csv` 4개만 있다. `biofile0.csv` 는 두 zip 에서 **바이트 동일**(sha256 동일)하다. `biodata.zip` 에만 `teams0`, `ballparks0`, `managers0`, `umpires0` 이 있다.
- `biofile.htm` 본문은 "8개 파일"이라고 설명하지만 `biodata.zip` 에는 7개(구형 `biofile.csv` 없음)뿐이다.
- 날짜는 `yyyymmdd`. `teams0`·`ballparks0` 등은 1898 이후만 포함한다.

### 이벤트 파일 ID 와 `biofile0.csv` 대조 (2019BOS.EVA)

- 이벤트 파일에서 뽑은 ID 589개 중 `biofile0.csv` 에 없는 것은 기록원(`info,oscorer`) ID 3개(`*701` 형태)와 자리표시자(`(none)`, 빈 값)뿐이었다.
- 선수(`start`/`sub`)와 심판 ID 는 모두 있었다. 한 시즌, 한 팀 파일에서만 확인했다.

## 이용 조건

[루트 README](../../README.md) 의 고지 문구를 데이터를 전달하거나 제품에 쓸 때 눈에 띄게 표시한다. 테스트 fixture 를 저장소에 넣을 때도 같은 문구를 둔다.

## 미확인

- 일괄 zip(`allevr` 등)의 내용
- 10년 묶음 zip 과 시즌별 zip 의 내용이 같은지
