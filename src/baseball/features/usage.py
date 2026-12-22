"""How a league used its pitchers, as known before a season starts (ADR 0013)."""

from __future__ import annotations

import duckdb

from baseball.features.labels import create_pitching_change_label

_SQL = """
create or replace temp view pitcher_usage as
with staff as (
  select season, game_id, batting_team, arg_min(pitcher_id, event_seq) as starter,
    count(distinct pitcher_id) as pitchers
  from event group by all
), starts as (
  select season, game_id, batting_team, any_value(pitchers) as pitchers,
    count(*) filter (is_pa and pitcher_id = starter) as starter_batters
  from event join staff using (season, game_id, batting_team) group by all
), per_game as (
  select season, league, avg(starter_batters) as starter_batters, avg(pitchers) as pitchers_per_game
  from starts join game using (season, game_id) group by all
), per_pa as (
  select season, league, avg(replaced::int) as change_rate
  from pitching_change_label join game using (season, game_id) group by all
)
select season + 1 as season, league, change_rate, starter_batters, pitchers_per_game
from per_game join per_pa using (season, league)
"""


def create_pitcher_usage(con: duckdb.DuckDBPyConnection) -> None:
    """Create the view ``pitcher_usage(season, league, ...)`` on a warehouse connection.

    The row for a season holds the averages of the *previous* season of the same
    league, so it never contains information from the season it describes. There is
    no row when that league has no previous season.
    """
    create_pitching_change_label(con)
    con.execute(_SQL)
