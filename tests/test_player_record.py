import duckdb
import numpy as np
import pytest

from baseball.features import COUNTS, FEATURES, create_player_game_records, record_features, record_noise


def features(*events):
    """events: (result, pitch sequence) of one batter"""
    con = duckdb.connect()
    con.execute(
        "create table event (season int, game_id text, batter_id text, pitcher_id text, "
        "result text, pitches text, is_pa bool)"
    )
    con.executemany("insert into event values (2000, 'G', 'b', 'p', ?, ?, true)", [list(e) for e in events])
    con.execute("insert into event values (2000, 'G', 'b', 'p', null, 'B', false)")  # a steal: not a PA
    create_player_game_records(con)
    out = {}
    for kind in ("batter", "pitcher"):
        counts = con.execute(f"select {', '.join(COUNTS)} from {kind}_game_record").fetchall()
        out[kind] = dict(zip(FEATURES, record_features(np.array(counts, float))[0]))
    assert out["batter"] == pytest.approx(out["pitcher"], nan_ok=True)
    return out["batter"]


def test_rates_and_pitch_numbers():
    f = features(("K", "CSS"), ("HR", "X"), ("S", "B.>1BX"), ("OUT", "BX"))
    assert f["k"] == f["hr"] == f["single"] == f["other"] == 0.25
    assert f["pitches_per_pa"] == (3 + 1 + 3 + 2) / 4  # pickoffs and markers are not pitches
    assert f["first_pitch_rate"] == 0.25
    assert f["hit_pitch_number"] == 2


def test_errors_and_interference_are_other_and_ground_rule_doubles_are_doubles():
    f = features(("E", "X"), ("FC", "X"), ("C", "B"), ("DGR", "X"))
    assert (f["other"], f["double"]) == (0.75, 0.25)


def test_unknown_pitches_are_nan_not_zero():
    f = features(("K", None), ("S", None), ("S", "X"))
    assert np.isnan([f["pitches_per_pa"], f["first_pitch_rate"], f["hit_pitch_number"]]).all()
    assert f["k"] == pytest.approx(1 / 3)


def test_no_hits_leaves_only_the_hit_pitch_number_unknown():
    f = features(("K", "CSS"), ("OUT", "X"))
    assert np.isnan(f["hit_pitch_number"]) and f["pitches_per_pa"] == 2


def test_noise_is_the_chance_variation_of_the_features():
    rng = np.random.default_rng(0)
    k = rng.binomial(400, 0.2, size=20000)
    counts = np.zeros((20000, len(COUNTS)))
    counts[:, COUNTS.index("pa")] = 400
    counts[:, COUNTS.index("k")] = k
    noise = record_noise(counts)
    assert noise[0, 0] == pytest.approx(record_features(counts)[:, 0].var(), rel=0.05)
    assert np.isnan(noise[:, 8:]).all()  # no pitch data
