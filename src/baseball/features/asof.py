"""A player's record as known before a game (ADR 0016). This is its only definition.

Two steps, both on the counts of ``player_record``:

1. every earlier game counts, but its weight halves with every year that has passed;
2. each feature is pulled towards the league's previous season, as if the player had
   also had ``PRIOR_PA`` plate appearances of an average player.
"""

from __future__ import annotations

import duckdb
import numpy as np
import pyarrow as pa

from baseball.features.bullpen import create_bullpen, create_usual_batters
from baseball.features.player_record import COUNTS, FEATURES, KINDS, OUTCOMES, PITCH_FEATURES, create_player_game_records

HALF_LIFE_DAYS = 365.0

# Plate appearances (for hit_pitch_number: hits) after which a player's own record and the league
# count equally. Fitted on MLB 1990-2015 with scripts/fit_shrinkage.py.
PRIOR_PA = {
    "batter": dict(k=43, bb=87, hbp=176, single=176, double=609, triple=358, hr=87,
                   pitches_per_pa=61, first_pitch_rate=87, hit_pitch_number=51),
    "pitcher": dict(k=104, bb=148, hbp=609, single=428, double=1237, triple=3000, hr=609,
                    pitches_per_pa=124, first_pitch_rate=358, hit_pitch_number=176),
}  # fmt: skip
_OTHER = FEATURES.index("other")


def feature_sums(counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Counts to (numerator, denominator) of every feature; both can be added up over games."""
    c = dict(zip(COUNTS, counts.T, strict=True))
    outcomes = [c[name] for name in OUTCOMES]
    top = [*outcomes, c["pa"] - sum(outcomes), c["pitches"], c["first_pitch"], c["hit_pitches"]]
    bottom = [c["pa"]] * 8 + [c["pa_seen"], c["pa_seen"], c["hits_seen"]]
    return np.column_stack(top), np.column_stack(bottom)


def decayed_before(counts: np.ndarray, player: np.ndarray, day: np.ndarray, half_life: float = HALF_LIFE_DAYS):
    """For every game the decayed sum of the same player's earlier games, the game itself left out.

    Rows must be sorted by player, then by time.
    """
    n = len(counts)
    first = np.maximum.accumulate(np.where(np.r_[True, player[1:] != player[:-1]], np.arange(n), 0))
    nth = np.arange(n) - first
    order = np.argsort(nth, kind="stable")
    bounds = np.searchsorted(nth[order], np.arange(nth.max() + 2))
    out = np.zeros_like(counts, dtype=float)
    for k in range(1, nth.max() + 1):  # the k-th game of all players at once
        rows = order[bounds[k] : bounds[k + 1]]
        weight = 0.5 ** ((day[rows] - day[rows - 1]) / half_life)
        out[rows] = (out[rows - 1] + counts[rows - 1]) * weight[:, None]
    return out


def shrink(counts: np.ndarray, league: np.ndarray, prior: np.ndarray) -> np.ndarray:
    """Features pulled towards ``league`` (rows x FEATURES); nan where the league value is nan.

    Each outcome is pulled by its own amount, so ``other`` is what the rest leave over:
    otherwise the outcome rates would not add up to one.
    """
    top, bottom = feature_sums(counts)
    x = (top + prior * league) / (bottom + prior)
    x[:, _OTHER] = 1 - x[:, :_OTHER].sum(axis=1)
    return x


def prior_pa(kind: str) -> np.ndarray:
    """PRIOR_PA in the order of FEATURES (the value for ``other`` has no effect)."""
    return np.array([PRIOR_PA[kind].get(f, 1) for f in FEATURES], dtype=float)


def league_means(con: duckdb.DuckDBPyConnection) -> dict[tuple[int, str], np.ndarray]:
    """(season, league) to the features of that league's *previous* season.

    Pitch features are nan if pitches are known for less than half of its plate appearances.
    """
    sums = ", ".join(f"sum({c})" for c in COUNTS)
    rows = con.execute(
        f"select season, league, {sums} from batter_game_record join game using (season, game_id) group by all"
    ).fetchall()
    means = {}
    for season, league, *values in rows:
        counts = np.array([values], dtype=float)
        top, bottom = feature_sums(counts)
        with np.errstate(divide="ignore", invalid="ignore"):
            mean = (top / bottom)[0]
        if counts[0, COUNTS.index("pa_seen")] < 0.5 * counts[0, COUNTS.index("pa")]:
            mean[PITCH_FEATURES] = np.nan
        means[season + 1, league] = mean
    return means


def player_games(con: duckdb.DuckDBPyConnection, kind: str) -> dict[str, np.ndarray]:
    """Per-game counts of every player in order of time; ``counts`` is rows x COUNTS.

    A batter in the lineup who never came to bat has a row of zeros: he may have been due up, and
    a missing row would give away that a pinch hitter took his place. The same goes for a pitcher in the
    bullpen who was not used.
    """
    records = f"select season, game_id, person_id, {', '.join(COUNTS)} from {kind}_game_record"
    if kind == "batter":
        records += f""" union all
            select distinct season, game_id, person_id, {', '.join('0' for _ in COUNTS)}
            from lineup anti join batter_game_record using (season, game_id, person_id) where batting_order > 0"""
    else:
        records += f""" union all
            select distinct season, game_id, pitcher_id, {', '.join('0' for _ in COUNTS)}
            from bullpen b anti join pitcher_game_record r
              on r.season = b.season and r.game_id = b.game_id and r.person_id = b.pitcher_id"""
    data = con.execute(
        f"""select r.season, r.game_id, person_id, league, date_diff('day', date '1900-01-01', date) as day,
              {", ".join("r." + c for c in COUNTS)}
            from ({records}) r join game g using (season, game_id)
            order by person_id, date, number, r.game_id"""
    ).fetchnumpy()
    data["counts"] = np.column_stack([data.pop(c) for c in COUNTS]).astype(float)
    return data


def create_asof_records(con: duckdb.DuckDBPyConnection) -> None:
    """Create the tables ``batter_asof`` and ``pitcher_asof``: one row per player and game.

    A row holds what was known before that game: FEATURES, ready for Player2Vec, and ``weight``,
    the decayed number of plate appearances behind them (0 for a debut). The features are null
    where the league has no previous season, the pitch features also where it has no pitch data.
    """
    create_player_game_records(con)
    create_bullpen(con)
    create_usual_batters(con)
    means = league_means(con)
    unknown = np.full(len(FEATURES), np.nan)
    for kind in KINDS:
        g = player_games(con, kind)
        before = decayed_before(g["counts"], g["person_id"], g["day"].astype(float))
        keys, inverse = np.unique(g["season"].astype(str) + g["league"].astype(str), return_inverse=True)
        league = np.array([means.get((int(k[:4]), k[4:]), unknown) for k in keys])[inverse]
        x = shrink(before, league, prior_pa(kind))
        columns = {name: pa.array(g[name]) for name in ("season", "game_id", "person_id")}
        columns["weight"] = pa.array(before[:, COUNTS.index("pa")])
        columns |= {f: pa.array(x[:, i], from_pandas=True) for i, f in enumerate(FEATURES)}
        con.register("asof_rows", pa.table(columns))
        con.execute(f"create or replace temp table {kind}_asof as select * from asof_rows")
        con.unregister("asof_rows")
