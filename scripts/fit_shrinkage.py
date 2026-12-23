"""Fits PRIOR_PA of baseball.features.asof and tests it on later seasons.

    python scripts/fit_shrinkage.py WAREHOUSE KIND [HALF_LIFE_YEARS]

Every sampled game of 1990 and later: the record before the game predicts the player's next
games of that season (40 for a batter, 15 for a pitcher). The priors are chosen on seasons up
to 2015; the errors printed are those of 2016 and later, relative to how far players are from
the league mean.
"""

import sys

import numpy as np

from baseball.features import FEATURES, create_player_game_records
from baseball.features.asof import PRIOR_PA, decayed_before, feature_sums, league_means, player_games, prior_pa, shrink
from baseball.warehouse import connect

GRID = np.r_[0.001, np.geomspace(3, 3000, 40)]


def main(warehouse: str, kind: str, half_life: str = "1") -> None:
    con = connect(warehouse)
    create_player_game_records(con)
    means = league_means(con)
    g = player_games(con, kind)
    counts, season, n = g["counts"], g["season"].astype(int), len(g["season"])
    before = decayed_before(counts, g["person_id"], g["day"].astype(float), 365 * float(half_life))

    stint = np.r_[True, (g["person_id"][1:] != g["person_id"][:-1]) | (season[1:] != season[:-1])].cumsum()
    rows = np.sort(np.random.default_rng(0).choice(np.flatnonzero(season >= 1990), 150_000, replace=False))
    end = np.minimum(rows + {"batter": 40, "pitcher": 15}[kind], np.searchsorted(stint, stint[rows], side="right"))
    total = np.vstack([np.zeros(counts.shape[1]), counts.cumsum(0)])
    top, weight = feature_sums(total[end] - total[rows])
    keep = weight[:, 0] >= 80
    rows, top, weight = rows[keep], top[keep], weight[keep]
    league = np.array([means[season[i], g["league"][i]] for i in rows])
    with np.errstate(divide="ignore", invalid="ignore"):
        actual = np.where(weight > 0, top / weight, 0)
    train = season[rows] <= 2015

    def error(x, mask):
        return (weight * (x - actual) ** 2)[mask].sum(0) / weight[mask].sum(0)

    spread = error(league, train)
    fits = np.array([error(shrink(before[rows], league, m), train) for m in GRID])
    best = GRID[fits.argmin(0)].round().astype(int)
    print(f"{kind}, half-life {half_life} years, {n:,} player-games")
    print("  fitted ", {f: m for f, m in zip(FEATURES, best.tolist()) if f != "other"})
    print("  in use ", PRIOR_PA[kind])
    for name, x in (("league mean", league), ("in use", shrink(before[rows], league, prior_pa(kind)))):
        print(f"  error after 2015, {name:12} {(error(x, ~train) / spread).mean():.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
