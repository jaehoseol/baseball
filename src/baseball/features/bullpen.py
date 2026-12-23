"""Who could relieve in a game (ADR 0023). This is its only definition.

Retrosheet has no list of the available pitchers, so they are taken from what the team did before the game.
"""

from __future__ import annotations

import duckdb

DAYS = 10
OPENING_DAYS = 5  # until then the last DAYS of the team's previous season count too

_SQL = f"""
create or replace temp table bullpen as
with thrown as (
  select season, game_id, batting_team, pitcher_id, min(event_seq) as entered from event group by all
), appearance as (
  select t.season, t.game_id, pitcher_id, date, number, batting_team, case when batting_team = 0 then home else visitor end as team,
    entered = min(entered) over (partition by t.season, t.game_id, batting_team) as started
  from thrown t join game g using (season, game_id)
), span as (
  select season, team, min(date) as opened, max(date) as closed from appearance group by all
), team_game as (
  select distinct a.season, game_id, batting_team, team, date, number, opened from appearance a join span using (season, team)
), recent as (
  select t.season, t.game_id, t.batting_team, pitcher_id, a.started
  from team_game t join appearance a on a.season = t.season and a.team = t.team
    and a.date between t.date - {DAYS} and t.date and (a.date < t.date or a.number < t.number)
  union all
  select t.season, t.game_id, t.batting_team, pitcher_id, a.started
  from team_game t join span s on s.season = t.season - 1 and s.team = t.team
    join appearance a on a.season = s.season and a.team = s.team and a.date >= s.closed - {DAYS}
  where t.date < t.opened + {OPENING_DAYS}
)
select season, game_id, batting_team, pitcher_id from recent group by all having avg(started::int) < 0.5
"""


def create_bullpen(con: duckdb.DuckDBPyConnection) -> None:
    """Create the table ``bullpen(season, game_id, batting_team, pitcher_id)``.

    One row per game, team in the field (named by who bats, as in ``event``) and pitcher who appeared for that
    team in the DAYS before the game and started less than half of those games. Whoever has already pitched in
    the game itself has to be left out by the reader, who knows the moment.
    """
    con.execute(_SQL)
