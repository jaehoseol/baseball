"""Rules that only some leagues have."""

import numpy as np

from baseball.features import MATCHUP
from baseball.learn.pc_score import may_change


def test_three_batters_or_the_end_of_the_inning_where_the_rule_exists():
    matchup = np.zeros((5, len(MATCHUP)))
    matchup[:, MATCHUP.index("batters_faced")] = [1, 2, 3, 1, 1]
    moments = {
        "matchup": matchup,
        "inning_over": np.array([False, False, False, True, False]),
        "three_batter_minimum": np.array([True, True, True, True, False]),
    }
    assert may_change(moments).tolist() == [False, False, True, True, True]
