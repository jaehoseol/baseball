# KBO 어댑터: raw 저장소, 작업 상태 큐, 파서 검증

- 상태: **Draft**
- 근거: [0005](../decisions/0005-no-legacy-data-recrawl.md), [0006](../decisions/0006-mlb-first-implementation-order.md), [0010](../decisions/0010-no-server-db-kbo-raw-on-google-drive.md)

> **수집 보류 (2026-12-23).** koreabaseball.com 은 사전 승인 없는 자동 수집을 금지한다. KBO 의 서면 동의나 공식 API 를 얻기 전에는
> 이 사이트에 자동 요청을 보내지 않는다.
>
> - `robots.txt`: `User-agent: *` 에 `Disallow: /`. 첫 줄은 "본 사이트의 데이터를 사전 승인 없이 자동 수집·크롤링·복제하는 행위를 금지합니다."
> - [이용약관](https://www.koreabaseball.com/Etc/Policy.aspx) "크롤링 등 자동화 수집 행위의 금지": 사전 서면 동의 또는 공식 API 없이 자동화 수단으로 대량 반복 수집하는 것을 금지한다.
>   수집한 데이터의 재배포, 타 플랫폼 연동, 2차 가공 활용도 금지한다.
>
> 아래의 "사이트 응답에서 확인한 것"은 이 규정을 확인하기 전에 시험한 결과다.

## 출처 후보 (2026-12-26 조사, 미정)

네이버의 규칙은 원문을 읽었다. 나머지는 웹 검색 결과의 요약만 읽었고 약관 전문은 확인하지 못했다.

| 후보 | 확인한 것 | 문제 |
|---|---|---|
| Sportradar Global Baseball API | KBO 시즌에 투구 단위 중계가 있다고 [문서](https://developer.sportradar.com/baseball/docs/global-baseball-ig-overview)에 적혀 있다. 무료 체험이 있다 | 체험은 비상업적 내부 평가용이다. 가격, 과거 시즌의 시작, 모델 학습 허용 여부는 모른다. 2024년 KBO 예시 응답에는 중계가 없다고 되어 있다 |
| Sports2i(공식 기록 업체), Statiz | 도움을 받아 자료를 얻었다는 [칼럼](https://www.starnewskorea.com/sports/2026/12/20/2026121620251267678)이 있다 | 공개된 신청 절차나 가격을 찾지 못했다 |
| 네이버 스포츠 | [연구 논문](https://arxiv.org/abs/2407.15779)이 2021~2024년 자료를 모아 썼다 | 2026-12-26 에 읽은 `m.sports.naver.com/robots.txt` 는 첫 화면과 `/index` 말고는 모든 경로를 막는다(네이버 검색 로봇만 예외). 중계 주소 `/game/.../relay` 도 막혀 있다. [약관](https://policy.naver.com/rules/service.html)(2026-12-16 적용)은 허락 없이 자동화된 수단으로 게시물 등을 수집하는 것을 금지한다 |
| 개인이 올린 모음([Hugging Face](https://huggingface.co/datasets/slothman3878/kbo_playbyplay) 등) | 투구 단위 자료가 있다 | 출처와 라이선스를 확인하지 못했다. 원 출처가 수집을 금지했다면 받아 쓰는 것도 같은 문제가 있다 |
| 공공데이터포털 | 뉴스 메타데이터뿐이다 | 경기 기록이 아니다 |

KBO 에 대한 지식은 `baseball.sources.kbo` 아래 `collect` 와 `parse` 두 하위 패키지에만 둔다.

## baseball.sources.kbo.collect

- 수집 대상: 일정, 중계 텍스트, 라인스코어, 라인업/엔트리, 선수 정보.
- 파싱은 하지 않는다. 산출물은 **불변 raw 저장소**다.
  - 경로 규약 예: `source/game_id/종류/수집시각.html` (확정 전)
  - 파일 해시와 수집 메타데이터를 manifest 로 남긴다.
  - 보관은 월별 압축 묶음으로 Google Drive 에 한다(파일당 7MB 미만). 묶음의 sha256 과 Drive 파일 ID 를 git 의 manifest 에 두고, 받을 때마다 대조한다.
- 사이트 응답에서 확인한 것(2026-12-22):
  - 일정(`GetScheduleList`)은 브라우저 `User-Agent`·`Referer` 와 `srIdList=0, 9` 로 요청했을 때 JSON 이 왔다. 이 셋이 없던 첫 요청에는 **HTTP 200 으로 오류 페이지**가 왔다(셋 중 무엇이 원인인지는 가리지 않았다). 상태 코드만으로 성공을 판단하면 안 된다.
  - 2010년과 2019년 각 3경기에서 중계 텍스트와 박스스코어를 받았다.
- 덮어쓰는 캐시는 쓰지 않는다. 파서가 바뀌면 raw 에서 다시 처리한다.

### 기존 `ai_coach` 의 수집 방식 (참고)

`engine/collector/crawler.py` 를 읽어 정리한 것이다. 출처는 모두 koreabaseball.com 이고 네이버 등 다른 출처는 없다.

| 자료 | 단위 | 방법 |
|---|---|---|
| 문자 중계, 중계 창 머리(점수판) | 경기 | 화면용 HTML 주소에 POST |
| 박스스코어, 스코어보드 | 경기 | 사이트 내부 JSON 주소에 POST |
| 일정 | 월 | 사이트 내부 JSON 주소에 POST |
| 로스터 | 경기, 팀 | 웹 화면의 폼을 흉내 내 POST |
| 선수 일별 기록 | 선수, 시즌 | 헤드리스 크롬(Selenium) |
| 선수 이동 | 월 | 사이트 내부 JSON 주소에 POST |

- 공식 API 나 KBO 의 허가를 쓴 흔적은 없다. robots.txt 도 확인하지 않는다.
- 시리즈 번호를 모르므로 경기마다 0~9 를 맞을 때까지 차례로 요청했다(사이 0.05초).
- 받은 원문이 아니라 BeautifulSoup 이 고쳐 쓴 HTML 을 저장했다. 새 수집기는 원문 바이트를 그대로 보관한다.

## 작업 상태 큐

작업 상태를 불리언 플래그로 두지 않고 테이블로 둔다. 서버 DB 는 쓰지 않는다(저장 형식은 미정).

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
