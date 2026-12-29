"""The models in models/ have to fit the code next to them (ADR 0034)."""

import json
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from baseball.features import FEATURES, MANAGER, MATCHUP, PA_OUTCOMES  # noqa: E402
from baseball.learn import manager  # noqa: E402
from baseball.model import matchup, player2vec  # noqa: E402

SETS = sorted(p for p in (Path(__file__).parent.parent / "models").iterdir() if p.is_dir())


@pytest.mark.parametrize("models", SETS, ids=lambda p: p.name)
def test_stored_models_load_and_answer(models):
    seasons = {json.loads(p.read_text())["last_season"] for p in models.glob("*/meta.json")}
    assert seasons == {int(models.name)}
    vectors = {kind: player2vec.load(models / f"{kind}2vec") for kind in ("pitcher", "batter")}
    model = matchup.load_matchup_model(models / "matchup")
    for kind, vector in vectors.items():  # trained on these very vectors
        inside = getattr(model, f"{kind}2vec").state_dict()
        assert all(torch.equal(inside[name], value) for name, value in vector.state_dict().items())
    record = vectors["pitcher"].center[None].float()
    assert record.shape == (1, len(FEATURES))
    odds = model(record, record, record[:, : len(PA_OUTCOMES)], torch.zeros(1, len(MATCHUP))).exp()
    assert odds.sum().item() == pytest.approx(1, abs=1e-4)
    data = {"x": np.full((3, len(MANAGER)), np.nan, dtype="float32"), "side": np.zeros(3, dtype=int)}
    chance = manager.predict(manager.load_manager_model(models / "manager"), data)
    assert ((chance >= 0) & (chance <= 1)).all()
