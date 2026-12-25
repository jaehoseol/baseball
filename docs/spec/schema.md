# 웨어하우스 스키마 (`baseball.warehouse`)

- 상태: **Draft** — MLB 1907~2026 전체를 적재해 검증했다. KBO 를 적재해 보기 전이고, 파생 집계 테이블은 아직 없다
- 근거: [0003](../decisions/0003-files-canonical-parquet-duckdb.md), [0010](../decisions/0010-no-server-db-kbo-raw-on-google-drive.md), [0011](../decisions/0011-person-id-by-league-prefix.md)
- 컬럼의 정의는 `src/baseball/warehouse/schema.py` 가 기준이다

정본(이벤트 파일)을 상태 엔진으로 재생해 Parquet 로 쓴다. 언제든 다시 만들 수 있으므로 보관하지 않는다.
DuckDB 파일은 만들지 않는다. `connect()` 가 메모리 DuckDB 에 Parquet 를 가리키는 뷰를 연다.

## 테이블

시즌 테이블은 `<root>/<테이블>/season=<연도>/data.parquet` 이고, 읽을 때 `season` 컬럼이 붙는다.

| 테이블 | 한 행 | 키 |
|---|---|---|
| `game` | 경기 | `game_id` |
| `lineup` | 선발 또는 교체 한 명 | `(game_id, entry_seq)` |
| `event` | 플레이 하나: 직전 상황 + 결과 | `(game_id, event_seq)` |
| `runner_move` | 플레이에서 움직인 주자(타자 포함) 한 명 | `(game_id, event_seq, base_from)` |
| `pitching_change` | 투수 교체. `sub` 레코드에서 파생 | `(game_id, event_seq, pitcher_in)` |
| `anomaly` | 엔진이 보고한 이상 | |
| `person`, `team`, `park` | Retrosheet `biodata.zip` 의 `biofile0`, `teams0`, `ballparks0`. 컬럼은 원본 그대로, 전부 텍스트 | `id`, `team`, `site` |

## 읽을 때 알아야 할 것

- **`NP` 는 이벤트가 아니다.** 교체 위치 표시일 뿐이라 `event` 에 넣지 않는다. `event_seq` 는 실제 플레이만 0부터 센다.
- `lineup.event_seq`, `pitching_change.event_seq` 는 그 교체가 **적용되는 첫 이벤트**다.
- `game.league`: `AL NL FL NGL`(페더럴, 흑인 리그). 확장자별 리그 이름은 소스가 `leagues.json` 으로 주고, 거기에 없는 확장자는 오류로 멈춘다. 인터리그 경기도 파일이 속한 리그, 즉 홈팀의 리그다.
- `league_rule(league, rule)`: 그 시즌에 리그가 따른 규칙. 소스의 `rules.json` 에서 온다. 행이 없으면 그 규칙이 없다. ([0031](../decisions/0031-league-rules-as-options.md))
- 팀은 0 원정, 1 홈. `home_bats_first` 인 경기에서도 같다.
- `result`: `S D DGR T HR W HP K FC E C FLE OUT`. 주루만 있는 플레이는 null. 고의사구는 `W` 이고 `is_ibb` 로 구분한다.
- 타수(AB) = `is_pa and result not in ('W','HP','C') and not is_sh and not is_sf`
- `balls`, `strikes` 는 모르면 null 이다.
- `pitching_change.balls`, `strikes` 는 교체 때의 카운트다. 507,194건에만 있고 2000년 이후는 모두 있다. 0-0 이 아니면 타석 도중 교체다(4,381건).
- `runner_move.base_to`: `1 2 3 H`, 아웃은 `X`. 제자리에 머문 주자는 행이 없다.
- `pitching_change` 에는 특이한 행이 있다. 교체 라벨은 이 표가 아니라 `event` 에서 계산한다. ([0012](../decisions/0012-pitching-change-label.md))
  - 같은 시점에 두 번 교체 136건. 예: `BSN190809180` 에서 매턴이 공 하나만 던지고 내려갔다.
  - 뒤따르는 이벤트가 없는 교체 61건. 예: `WAS201809260` 교체 직후 비로 종료.

## 빌드

```bash
python -m baseball.sources.retrosheet data 1907 2026
python -m baseball.warehouse data/events/retrosheet data/warehouse --bio data/bio
```

```python
from baseball.warehouse import connect
connect("data/warehouse").sql("select batter_id, count(*) from event where result = 'HR' group by 1 order by 2 desc limit 5")
```

- 시즌마다 입력 파일 해시, 코드 해시, `SCHEMA_VERSION` 을 `_meta/<연도>.json` 에 적는다. 모두 같으면 건너뛴다.
- 같은 입력과 코드에서는 같은 파일이 나온다. `build_id()` 는 내용 전체의 식별자이고, 모델이 무엇으로 학습했는지 기록할 때 쓴다.

## 검증 (2026-12-22, MLB 120개 시즌)

| 테이블 | 행 |
|---|---:|
| `game` | 207,176 |
| `event` | 16,410,771 |
| `runner_move` | 21,252,640 |
| `lineup` | 5,645,002 |
| `pitching_change` | 778,505 |

마스터를 포함해 187MB, 4코어 빌드 2분 14초.

- `scripts/check_warehouse.py`: 적재된 표만으로 집계한 득점, AB, H, 2B, 3B, HR, SH, SF, HBP, BB, IBB, K, SB, CS, GDP, CI 를 Game Log 와 409,536 팀-경기에서 대조했다.
  다른 것은 `BRO194707200` 의 AB 하나다(31 대 30).
- `runner_move` 의 아웃·득점 수는 모든 `event` 행의 `outs_made`, `runs` 와 같다.
- 모든 타자·투수·팀·구장 ID 가 마스터에 있다.

## 아직 없는 것

- `game_linescore`(이벤트에서 집계 가능), 시즌별 팀 이름·구단 계보
- as-of 집계(`baseball.features` 에서 만든다)
- 모델과 예측 결과. 정본에서 다시 만들 수 없으므로 웨어하우스에 두지 않는다. ([0010](../decisions/0010-no-server-db-kbo-raw-on-google-drive.md))
