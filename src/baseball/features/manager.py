"""What the manager reference sees after each plate appearance (ADR 0030)."""

from __future__ import annotations

import duckdb
import numpy as np

from baseball.features.labels import create_pitching_change_label
from baseball.features.situation import SITUATION, create_pitching_situation
from baseball.features.usage import create_pitcher_usage

APPEARANCES = 10  # earlier games that say how a pitcher is used
MAX_REST = 30  # days

LEAGUE_USAGE = ("change_rate", "starter_batters", "pitchers_per_game")
PITCHER_USAGE = ("usual_batters", "started", "rest")
HANDS = ("throws_left", "bats_left", "bats_both")
MANAGER = (*SITUATION, *LEAGUE_USAGE, *PITCHER_USAGE, *HANDS)

_RECENT = f"""
create or replace temp table recent_use as
with appearance as (
  select season, game_id, pitcher_id, max(batters_faced) as batters, bool_or(is_starter)::int as started
  from pitching_situation group by all
), before as (
  select season, game_id, pitcher_id, avg(batters) over earlier as usual_batters, avg(started) over earlier as started,
    date_diff('day', lag(date) over (partition by pitcher_id order by date, number, game_id), date) as rest
  from appearance join game using (season, game_id)
  window earlier as (partition by pitcher_id order by date, number, game_id
    rows between {APPEARANCES} preceding and 1 preceding)
)
select * replace (case when rest > {MAX_REST} then {MAX_REST} else rest end as rest) from before
"""

_SQL = f"""
create or replace temp view manager_input as
select s.season, s.game_id, s.event_seq, s.batting_team, l.replaced, {", ".join(f"s.{name}" for name in SITUATION)},
  u.change_rate, u.starter_batters, u.pitchers_per_game, r.usual_batters, r.started, r.rest,
  p.throws = 'L' as throws_left, b.bats = 'L' as bats_left, b.bats = 'B' as bats_both
from pitching_situation s
join game g using (season, game_id)
left join pitching_change_label l using (season, game_id, event_seq)
left join pitcher_usage u on u.season = s.season and u.league = g.league
left join recent_use r on r.season = s.season and r.game_id = s.game_id and r.pitcher_id = s.pitcher_id
left join person p on p.id = s.pitcher_id
left join person b on b.id = s.next_batter_id
"""


def create_manager_inputs(con: duckdb.DuckDBPyConnection) -> None:
    """Create the view ``manager_input``: one row per completed plate appearance, with the label ``replaced``.

    How the pitcher is used comes from his last games before this one, in any season. Nothing is known about
    a pitcher in his first game, nor about a league in its first season: those values are null.
    """
    create_pitching_situation(con)
    create_pitcher_usage(con)
    create_pitching_change_label(con)
    con.execute(_RECENT)
    con.execute(_SQL)


def _load(con, first_season: int, last_season: int, percent: int, game: str | None) -> dict[str, np.ndarray]:
    result = con.execute(
        f"""select season, game_id, event_seq, batting_team, replaced::float as replaced,
              {", ".join(f"{name}::float as {name}" for name in MANAGER)}
            from manager_input where season between ? and ? and hash(game_id) % 100 < ? and game_id = coalesce(?, game_id)
            order by season, game_id, batting_team, event_seq""",
        [first_season, last_season, percent, game],
    ).fetchnumpy()

    def floats(name):
        return np.ma.filled(result[name], np.nan).astype("float32")

    out = {name: np.asarray(result[name]) for name in ("season", "game_id", "event_seq", "batting_team")}
    return out | {"replaced": floats("replaced"), "x": np.column_stack([floats(name) for name in MANAGER])}


def load_manager_inputs(
    con: duckdb.DuckDBPyConnection, first_season: int, last_season: int, percent: int = 100, game: str | None = None
) -> dict[str, np.ndarray]:
    """``x`` (rows x MANAGER, nan for unknown), ``replaced`` (nan where there is no label), ``side`` and the keys.

    ``side`` numbers the fielding side of each game from 0; its rows are consecutive and in order of play.
    ``percent`` takes a sample of the games, ``game`` a single one.
    """
    # in parts, because all seasons at once need more memory than they are worth
    parts = [
        _load(con, first, min(first + 9, last_season), percent, game) for first in range(first_season, last_season + 1, 10)
    ]
    out = {name: np.concatenate([part[name] for part in parts]) for name in parts[0]}
    new = np.ones(len(out["season"]), dtype=bool)
    for i, name in enumerate(("season", "game_id", "batting_team")):
        changed = out[name][1:] != out[name][:-1]
        new[1:] = changed if i == 0 else new[1:] | changed
    out["side"] = np.cumsum(new) - 1
    return out
