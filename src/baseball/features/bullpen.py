"""Who could relieve in a game (ADR 0023, 0040) and who of them needs rest (ADR 0033). This is its only definition.

Retrosheet has no list of the available pitchers, so they are taken from what the team did before the game.
"""

from __future__ import annotations

import duckdb

DAYS = 10
OPENING_DAYS = 5  # until then the last DAYS of the team's previous season count too

_TIME = "date_diff('day', date '1800-01-01', date) * 10 + number"  # orders the games of a day too

_SQL = f"""
create or replace temp table bullpen_member as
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
), member as (
  select season, game_id, batting_team, pitcher_id, team, {_TIME} as time, avg(batters) filter (not started) as batters
  from recent join team_game using (season, game_id, batting_team) group by all having avg(started::int) < 0.5
), pitched as (
  select pitcher_id, team, {_TIME} as time from appearance
)
select season, game_id, batting_team, m.pitcher_id, batters
from member m asof join pitched p on p.pitcher_id = m.pitcher_id and p.time < m.time
where p.team = m.team  -- or he has joined another team since
"""

SEASONS = 3  # before the season, that say what managers do with tired pitchers
ENOUGH = 30  # rows to go by; with fewer a coarser description of the workload is used

# batters faced yesterday (or earlier today), two and three days ago, in classes
_LOAD = """
create or replace temp table bullpen_load as
with worked as (
  select pitcher_id, date, number, count(*) filter (is_pa) as batters
  from event join game using (season, game_id) group by all
), load as (
  select b.season, b.game_id, b.batting_team, b.pitcher_id, b.batters, g.league,
    coalesce(sum(w.batters) filter (w.date >= g.date - 1), 0) as d1,
    coalesce(sum(w.batters) filter (w.date = g.date - 2), 0) as d2,
    coalesce(sum(w.batters) filter (w.date = g.date - 3), 0) as d3
  from bullpen_member b join game g using (season, game_id)
  left join worked w on w.pitcher_id = b.pitcher_id
    and w.date between g.date - 3 and g.date and (w.date < g.date or w.number < g.number)
  group by all
)
select l.* exclude (d1, d2, d3),
  case when d1 = 0 then 0 when d1 <= 3 then 1 when d1 <= 5 then 2 when d1 <= 8 then 3 when d1 <= 12 then 4 else 5 end as one,
  case when d2 = 0 then 0 when d2 <= 8 then 1 when d2 <= 12 then 2 else 3 end as two,
  case when d3 = 0 then 0 when d3 <= 12 then 1 else 2 end as three,
  exists (from worked w join game g on g.season = l.season and g.game_id = l.game_id
    where w.pitcher_id = l.pitcher_id and w.date = g.date and w.number = g.number) as pitched
from load l
"""

_AVAILABLE = f"""
create or replace temp table bullpen as
with own as (
  select *, avg(pitched::int) over (partition by season, league, pitcher_id) as usual from bullpen_load
), season_sum as (
  select season, league, one, two, three, count(*) as n, sum(pitched::int) as pitched, sum(usual) as usual from own group by all
), known as (
  select s.season, p.league, one, two, three, sum(n) as n, sum(pitched) as pitched, sum(usual) as usual
  from season_sum p join (select distinct season from season_sum) s on p.season between s.season - {SEASONS} and s.season - 1
  group by all
), fresh as (  -- in use, but not in the last two days
  select season, league, sum(pitched) / sum(usual) as rate from known where one = 0 and two = 0 and three = 1 group by all
), sets as (
  select season, league, one, two, three, grouping(two) + grouping(three) as coarse, sum(n) as n, sum(pitched) / nullif(sum(usual), 0) as rate
  from known group by grouping sets ((season, league, one, two, three), (season, league, one, two), (season, league, one))
), chance as (
  select season, league, one, two, three, coarse, least(sets.rate / fresh.rate, 1) as available
  from sets join fresh using (season, league) where n >= {ENOUGH}
)
select l.season, l.game_id, l.batting_team, l.pitcher_id, l.batters,
  case when l.one = 0 and l.two = 0 and l.three = 0 then 1
    else coalesce(a.available, b.available, c.available, 1) end as available
from bullpen_load l
left join chance a on a.coarse = 0 and a.season = l.season and a.league = l.league and a.one = l.one and a.two = l.two and a.three = l.three
left join chance b on b.coarse = 1 and b.season = l.season and b.league = l.league and b.one = l.one and b.two = l.two
left join chance c on c.coarse = 2 and c.season = l.season and c.league = l.league and c.one = l.one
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
    """Create the table ``bullpen(season, game_id, batting_team, pitcher_id, batters, available)``.

    One row per game, team in the field (named by who bats, as in ``event``) and pitcher who appeared for that
    team in the DAYS before the game, started less than half of those games and has not pitched for another team since (ADR 0040). ``batters`` is how many he faced on average when he relieved. Whoever has already pitched in
    the game itself has to be left out by the reader, who knows the moment.

    ``available`` is how likely he is to be fit to pitch after the work of his last three days: how much less often
    pitchers with that workload were used than they usually were, compared with those who had two days of rest. It
    comes from the same league in the SEASONS before, and is 1 where there are none.
    """
    con.execute(_SQL)
    con.execute(_LOAD)
    con.execute(_AVAILABLE)
