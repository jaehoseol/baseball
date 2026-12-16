# 0004 새 저장소에서 시작

- 상태: Accepted
- 날짜: 2026-12-12

## 맥락

기존 `jaehoseol/ai_coach` 는 KBO 종속 구조이고 git 이력에 평문 비밀값이 남아 있다.

## 결정

새 저장소 `jaehoseol/baseball` 에서 시작한다. 기존 코드는 규칙 추출용 레퍼런스로만 쓴다.

## 결과

- 깨끗한 이력으로 시작한다.
- 기존 casthandler 의 파싱 규칙은 새 `baseball.sources.kbo.parse` 로 옮기되, 출력이 Retrosheet 토큰이어야 하므로 재작성한다.
- 기존 저장소의 비밀값은 별도로 교체(rotate)해야 한다.

## 검토한 대안

- 기존 저장소의 새 디렉터리/브랜치: 이력과 비밀값이 그대로 남아 기각.
