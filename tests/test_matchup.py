"""The matchup model: its formula, that it learns, and that it survives saving."""

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from baseball.features import FEATURES, MATCHUP, PA_OUTCOMES  # noqa: E402
from baseball.learn.matchup import fit, save  # noqa: E402
from baseball.model.matchup import formula, load_matchup_model, predict  # noqa: E402
from baseball.model.player2vec import Player2Vec  # noqa: E402

RATES = np.array([0.2, 0.1, 0.01, 0.15, 0.05, 0.01, 0.03, 0.45], dtype="float32")


def rows(n, seed=0):
    rng = np.random.default_rng(seed)
    record = np.r_[RATES, 3.8, 0.12, 3.3].astype("float32")
    assert len(record) == len(FEATURES)
    x = rng.integers(0, 2, (n, len(MATCHUP))).astype("float32")
    strikeout = x[:, MATCHUP.index("pitcher_left")] == 1  # the formula cannot know this
    return {
        "pitcher": np.tile(record, (n, 1)),
        "batter": np.tile(record, (n, 1)),
        "league": np.tile(RATES, (n, 1)),
        "matchup": x,
        "outcome": np.where(strikeout, 0, 7).astype("int64"),
    }


def test_formula_returns_the_rates_of_the_only_player_who_is_not_average():
    average, special = torch.tensor(RATES)[None], torch.tensor(np.roll(RATES, 1))[None]
    assert torch.allclose(formula(special, average, average).exp(), special, atol=1e-6)
    assert torch.allclose(formula(average, special, average).exp(), special, atol=1e-6)


def test_model_learns_what_the_formula_misses_and_survives_saving(tmp_path):
    data = rows(4000)
    model = fit(data, Player2Vec(), Player2Vec(), epochs=30, batch=256)
    data["matchup"][0, MATCHUP.index("batter_left")] = np.nan  # unknown hand
    p = predict(model, data).exp()
    assert torch.allclose(p.sum(1), torch.ones(len(p)), atol=1e-5)
    left = data["matchup"][:, MATCHUP.index("pitcher_left")] == 1
    k = PA_OUTCOMES.index("k")
    assert p[left, k].min() > 0.9 and p[~left, k].max() < 0.1
    save(model, tmp_path, latent=8)
    assert torch.equal(predict(load_matchup_model(tmp_path), data).exp(), p)
