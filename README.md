# baseball

Retrosheet 이벤트 파일 포맷을 기준으로 야구 경기 데이터를 수집·변환·적재하고,
Pitcher2Vec / Batter2Vec 과 PC Score(투수를 바꾸면 얼마나 유리한가)를 학습·예측하는 프로젝트.

설계 문서는 [docs/README.md](docs/README.md) 에서 시작한다.

## 개발

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev,learn]"
.venv/bin/python -m pytest
```

실제 Retrosheet 파일로 왕복 테스트를 하려면 압축을 푼 이벤트 파일 디렉터리를 지정한다
(데이터는 git 에 넣지 않는다. [spec/sources-retrosheet](docs/spec/sources-retrosheet.md)).

```bash
RETROSHEET_DIR=/path/to/extracted/2019eve .venv/bin/python -m pytest tests/test_retro_roundtrip.py
```

## 데이터 출처 고지

이 프로젝트가 사용하는 MLB 데이터는 Retrosheet 에서 받은 것이다. Retrosheet 는 데이터를 전달하거나 제품에 쓸 때
아래 문장을 눈에 띄게 표시할 것을 요구한다.

> The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at 20 Sunset Rd., Newark, DE 19711. Retrosheet makes no guarantees of accuracy for the information that is supplied. Much effort is expended to make our website as correct as possible, but Retrosheet shall not be held responsible for any consequences arising from the use of the material presented here.

(출처: https://www.retrosheet.org/game.htm, 확인일 2026-12-16)
