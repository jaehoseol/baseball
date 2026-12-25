# models

학습된 모델. 폴더 이름은 학습에 쓴 마지막 시즌이다. ([0034](../docs/decisions/0034-models-in-git.md), [0035](../docs/decisions/0035-production-and-test-models.md))

- `2026/`: **실사용.** 1907~2026년 MLB 로 학습. 2027년 이후 경기에 쓴다. 성능을 시험할 데이터가 남아 있지 않다.
- `2015/`: **시험용.** 1907~2015년 MLB 로 학습. 2016~2026년 경기로 성능을 재거나 지난 경기를 볼 때 쓴다.

모델마다 `weights.pt` 와 `meta.json`(마지막 시즌, 행 수, 입력, 웨어하우스의 build id)이 있다.
Retrosheet 데이터로 학습했다. 데이터 고지는 [README](../README.md) 에 있다.
