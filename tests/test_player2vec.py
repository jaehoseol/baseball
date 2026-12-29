import numpy as np
import pytest

torch = pytest.importorskip("torch")

from baseball.features import FEATURES  # noqa: E402
from baseball.learn.player2vec import fit, save  # noqa: E402
from baseball.model.player2vec import load  # noqa: E402

NOISE = np.full((1500, len(FEATURES)), 0.003**2)


@pytest.fixture(scope="module")
def records():
    """Players that differ along two hidden traits; the last third has no pitch data."""
    rng = np.random.default_rng(0)
    traits = rng.normal(size=(1500, 2))
    x = 0.2 + 0.03 * traits @ rng.normal(size=(2, len(FEATURES))) + rng.normal(size=(1500, len(FEATURES))) * 0.003
    x[1000:, 8:] = np.nan
    return x


@pytest.fixture(scope="module")
def model(records):
    return fit(records, NOISE, epochs=40)


def test_vector_has_eight_finite_numbers_even_without_pitch_data(model, records):
    vectors = model(torch.tensor(records, dtype=torch.float32))
    assert vectors.shape == (1500, 8) and torch.isfinite(vectors).all()


def test_the_record_can_be_recovered_from_the_vector(model, records):
    with torch.no_grad():
        back = model.decode(model(torch.tensor(records[:1000], dtype=torch.float32))).numpy()
    error = ((back - records[:1000]) ** 2).mean(0) / records[:1000].var(0)
    assert error.max() < 0.2


def test_same_seed_same_model_and_saving_keeps_it(model, records, tmp_path):
    x = torch.tensor(records, dtype=torch.float32)
    save(model, tmp_path / "m", kind="batter")
    assert torch.equal(load(tmp_path / "m")(x), model(x))
    assert torch.equal(fit(records, NOISE, epochs=2)(x), fit(records, NOISE, epochs=2)(x))
