"""Win probability between half-innings, worked out by hand for a game with 0 or 1 run per half-inning."""

import numpy as np
import pytest

from baseball.features import WinTable
from baseball.features.win import TOP_RUNS


def runs(p):
    return np.array([1 - p, p] + [0] * (TOP_RUNS - 1))


@pytest.fixture
def table():
    even = np.stack([runs(0.5), runs(0.5)])
    return WinTable(even, even)


def test_last_inning(table):
    assert table.at(10, 0, 0) == 0.5
    assert table.at(9, 1, 1) == 1  # the home team does not bat any more
    assert table.at(9, 1, 0) == pytest.approx(0.5 + 0.5 * 0.5)
    assert table.at(9, 1, -1) == pytest.approx(0.5 * 0.5)
    assert table.at(9, 1, -2) == 0
    assert table.at(9, 0, 0) == pytest.approx(0.5)


def test_better_home_team_wins_more_ties():
    table = WinTable(np.stack([runs(0.2), runs(0.6)]), np.stack([runs(0.2), runs(0.6)]))
    assert table.at(12, 0, 0) == pytest.approx(0.6 * 0.8 / (0.6 * 0.8 + 0.4 * 0.2))


def test_runs_allowed_in_the_inning_under_way(table):
    top, bottom = table.fielding_team_wins([9, 9], [0, 1], [1, 1], [False, False])
    assert top[:3] == pytest.approx([1, 0.75, 0.25])  # the home team defends a lead of one, then bats
    assert bottom[:3] == pytest.approx([1, 0.5, 0])  # the visitors do, and do not bat again


def test_own_turn_at_bat_comes_first_after_an_inning(table):
    home, visitors = table.fielding_team_wins([9, 9], [0, 1], [0, 0], [True, True])
    # home team: bottom of the 8th, then the top of the 9th with 0 or 1 run allowed
    assert home[0] == pytest.approx(0.5 * 1 + 0.5 * 0.75) and home[1] == pytest.approx(0.5 * 0.75 + 0.5 * 0.25)
    # visitors: top of the 9th, then the bottom
    assert visitors[0] == pytest.approx(0.5 * 1 + 0.5 * 0.5) and visitors[1] == pytest.approx(0.5 * 0.5)


def test_own_turn_in_extra_innings_starts_with_the_runner():
    table = WinTable(np.stack([runs(0.5), runs(0.5)]), np.stack([runs(0.9), runs(0.9)]))
    # visitors bat in the top of the 10th, then allow nothing: they win if they scored
    assert table.fielding_team_wins([10], [1], [0], [True])[0, 0] == pytest.approx(0.9 + 0.1 * 0.5)


def test_a_game_can_be_over_before_the_next_time_in_the_field(table):
    # after the top of the 9th the home team bats: it wins with a run, otherwise the 10th begins
    after_ninth = table.fielding_team_wins([10], [0], [0], [True])[0]
    assert after_ninth[0] == pytest.approx(0.5 * 1 + 0.5 * 0.75)
    # visitors one behind bat in the 9th: without a run it is over
    behind = table.fielding_team_wins([9], [1], [-1], [True])[0]
    assert behind[0] == pytest.approx(0.5 * 0.5) and behind[1] == 0
