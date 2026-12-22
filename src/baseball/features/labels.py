"""The pitching change label (ADR 0012). This is its only definition."""

from __future__ import annotations

import duckdb

_SQL = """
create or replace temp view pitching_change_label as
select season, game_id, event_seq, pitcher_id,
  lead(pitcher_id) over next_pa != pitcher_id as replaced
from event where is_pa
window next_pa as (partition by season, game_id, batting_team order by event_seq)
"""


def create_pitching_change_label(con: duckdb.DuckDBPyConnection) -> None:
    """Create the view ``pitching_change_label`` on a warehouse connection.

    One row per completed plate appearance: does a different pitcher complete the
    same team's next plate appearance in the field? ``replaced`` is null for the
    team's last plate appearance of the game, where the question has no answer.
    """
    con.execute(_SQL)
