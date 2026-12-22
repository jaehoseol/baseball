"""The record of a player that Player2Vec reads (ADR 0014). This is its only definition.

Records are kept as counts per game, so that any period (a season, everything
before a date) is a plain sum, and turned into rates at the very end.
"""

from __future__ import annotations

import duckdb
import numpy as np

KINDS = ("batter", "pitcher")

OUTCOMES = ("k", "bb", "hbp", "single", "double", "triple", "hr")
COUNTS = ("pa", *OUTCOMES, "pa_seen", "pitches", "first_pitch", "hits_seen", "hit_pitches")
FEATURES = (*OUTCOMES, "other", "pitches_per_pa", "first_pitch_rate", "hit_pitch_number")
PITCH_FEATURES = slice(8, 11)  # undefined where pitches were not recorded
PITCH_VARIANCE = 3.6  # of the pitch number that ends a plate appearance; 3.2 to 3.6 in MLB, by decade and result

_HIT = "result in ('S', 'D', 'DGR', 'T', 'HR')"
# the codes for pitches; the others in the sequence mark pickoffs, substitutions and the like
_PITCHES = "nullif(length(regexp_replace(coalesce(pitches, ''), '[^ABCFHIKLMOPQRSTUVXY]', '', 'g')), 0)"
_SQL = f"""
create or replace temp view {{kind}}_game_record as
with pa as (select season, game_id, {{kind}}_id as person_id, result, {_PITCHES} as n from event where is_pa)
select season, game_id, person_id,
  count(*) as pa,
  count(*) filter (result = 'K') as k,
  count(*) filter (result = 'W') as bb,
  count(*) filter (result = 'HP') as hbp,
  count(*) filter (result = 'S') as single,
  count(*) filter (result in ('D', 'DGR')) as double,
  count(*) filter (result = 'T') as triple,
  count(*) filter (result = 'HR') as hr,
  count(n) as pa_seen,
  coalesce(sum(n), 0) as pitches,
  count(*) filter (n = 1) as first_pitch,
  count(n) filter ({_HIT}) as hits_seen,
  coalesce(sum(n) filter ({_HIT}), 0) as hit_pitches
from pa group by all
"""


def create_player_game_records(con: duckdb.DuckDBPyConnection) -> None:
    """Create the views ``batter_game_record`` and ``pitcher_game_record``: one row per player and game."""
    for kind in KINDS:
        con.execute(_SQL.format(kind=kind))


def record_features(counts: np.ndarray) -> np.ndarray:
    """Summed counts (rows x COUNTS) to the values of FEATURES.

    The pitch features are nan unless pitches are known for at least half of the
    plate appearances; ``hit_pitch_number`` is also nan for a player without a hit.
    """
    c = dict(zip(COUNTS, np.asarray(counts, dtype=float).T, strict=True))
    outcomes = np.stack([c[name] / c["pa"] for name in OUTCOMES], axis=1)
    other = 1 - outcomes.sum(axis=1)
    known = c["pa_seen"] >= 0.5 * c["pa"]
    with np.errstate(divide="ignore", invalid="ignore"):
        pitch = np.stack(
            [c["pitches"] / c["pa_seen"], c["first_pitch"] / c["pa_seen"], c["hit_pitches"] / c["hits_seen"]], axis=1
        )
    pitch[~known] = np.nan
    return np.column_stack([outcomes, other, pitch])


def record_noise(counts: np.ndarray) -> np.ndarray:
    """How far each value of ``record_features`` is off by chance: its sampling variance.

    A rate p over n plate appearances varies by p(1-p)/n, a mean pitch number by the
    variance of single plate appearances over n. nan where the feature is nan.
    """
    x = record_features(counts)
    c = dict(zip(COUNTS, np.asarray(counts, dtype=float).T, strict=True))
    p = np.nanmean(x, axis=0)
    single = p * (1 - p)
    single[FEATURES.index("pitches_per_pa")] = single[FEATURES.index("hit_pitch_number")] = PITCH_VARIANCE
    n = np.repeat(c["pa"][:, None], len(FEATURES), axis=1)
    n[:, PITCH_FEATURES] = np.column_stack([c["pa_seen"], c["pa_seen"], c["hits_seen"]])
    with np.errstate(divide="ignore"):
        return np.where(np.isnan(x), np.nan, single / n)
