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
  select season, game_id, batting_team, pitcher_id, min(event_seq) as entered, count(*) filter (is_pa) as batters
  from event group by all
), appearance as (
  select t.season, t.game_id, pitcher_id, batters, date, number, batting_team, case when batting_team = 0 then home else visitor end as team,
    entered = min(entered) over (partition by t.season, t.game_id, batting_team) as started
  from thrown t join game g using (season, game_id)
), span as (
  select season, team, min(date) as opened, max(date) as closed from appearance group by all
), team_game as (
  select distinct a.season, game_id, batting_team, team, date, number, opened from appearance a join span using (season, team)
), recent as (
  select t.season, t.game_id, t.batting_team, pitcher_id, a.started, a.batters
  from team_game t join appearance a on a.season = t.season and a.team = t.team
    and a.date between t.date - {DAYS} and t.date and (a.date < t.date or a.number < t.number)
  union all
  select t.season, t.game_id, t.batting_team, pitcher_id, a.started, a.batters
  from team_game t join span s on s.season = t.season - 1 and s.team = t.team
    join appearance a on a.season = s.season and a.team = s.team and a.date >= s.closed - {DAYS}
  where t.date < t.opened + {OPENING_DAYS}
)
select season, game_id, batting_team, pitcher_id, avg(batters) filter (not started) as batters from recent group by all having avg(started::int) < 0.5
"""


_USUAL = """
create or replace temp table usual_batters as
with thrown as (
  select season, game_id, batting_team, pitcher_id, min(event_seq) as entered, count(*) filter (is_pa) as batters
  from event group by all
), appearance as (
  select t.*, date, number, entered = min(entered) over (partition by t.season, t.game_id, batting_team) as started
  from thrown t join game g using (season, game_id)
), role as (
  select season + 1 as season, started, avg(batters) as batters from appearance group by all
)
select a.season, a.game_id, a.batting_team, a.pitcher_id, a.started, coalesce(
    avg(a.batters) over (partition by a.pitcher_id, a.started order by a.date, a.number rows between 10 preceding and 1 preceding),
    role.batters, case when a.started then 25 else 5 end) as batters
from appearance a left join role on role.season = a.season and role.started = a.started
"""


def create_usual_batters(con: duckdb.DuckDBPyConnection) -> None:
    """Create ``usual_batters(season, game_id, batting_team, pitcher_id, started, batters)`` for who did pitch in a game.

    How many he faced on average in his last ten starts, or in his last ten games in relief if he relieves in
    this one. Without any, the average of starters or relievers in the season before.
    """
    con.execute(_USUAL)


def create_bullpen(con: duckdb.DuckDBPyConnection) -> None:
    """Create the table ``bullpen(season, game_id, batting_team, pitcher_id, batters)``.

    One row per game, team in the field (named by who bats, as in ``event``) and pitcher who appeared for that
    team in the DAYS before the game and started less than half of those games. ``batters`` is how many he faced on average when he relieved. Whoever has already pitched in
    the game itself has to be left out by the reader, who knows the moment.
    """
    con.execute(_SQL)
