"""The situation right after a plate appearance, as PC Score sees it. This is its only definition.

Nothing in it is learned later than the moment the plate appearance ends (ADR 0012): not the runs
the pitcher's own team scores before he returns, not a pinch hitter sent up against his successor.
"""

from __future__ import annotations

import duckdb

from baseball.features.player_record import PITCHES

SITUATION = (
    "inning", "inning_over", "outs", "on_1b", "on_2b", "on_3b", "lead",
    "is_starter", "batters_faced", "runs_allowed", "reached", "pitches", "use_dh",
)  # fmt: skip

_SQL = f"""
create or replace temp table pitching_situation as
with e as (
  select *, {PITCHES} as n_pitches, outs + outs_made >= 3 as over,
    lead(runner_1b) over game as next_1b, lead(runner_2b) over game as next_2b, lead(runner_3b) over game as next_3b,
    first_value(pitcher_id) over (partition by season, game_id, batting_team order by event_seq) as starter
  from event window game as (partition by season, game_id order by event_seq)
), t as (
  select *,
    count(*) filter (is_pa) over stint as batters_faced,
    sum(runs) over stint as runs_allowed,
    count(*) filter (result in ('S', 'D', 'DGR', 'T', 'HR', 'W', 'HP')) over stint as reached,
    sum(n_pitches) filter (is_pa) over stint as pitches_thrown,
    count(*) filter (is_pa and n_pitches is null) over stint as pa_unseen,
    count(*) filter (is_pa) over (partition by season, game_id, batting_team order by event_seq) % 9 + 1 as next_slot
  from e window stint as (partition by season, game_id, batting_team, pitcher_id order by event_seq)
), bats as (
  select season, game_id, team, batting_order, event_seq, arg_max(person_id, entry_seq) as person_id
  from lineup where batting_order > 0 group by all
)
select t.season, t.game_id, t.event_seq, t.pitcher_id, t.batting_team, t.next_slot, bats.person_id as next_batter_id,
  t.inning, over as inning_over, t.outs + outs_made as outs,
  not over and next_1b is not null as on_1b,
  not over and next_2b is not null as on_2b,
  not over and next_3b is not null as on_3b,
  (case when batting_team = 0 then t.score_home - t.score_visitor else t.score_visitor - t.score_home end) - runs as lead,
  t.pitcher_id = starter as is_starter, batters_faced, runs_allowed, reached,
  case when pa_unseen = 0 then pitches_thrown end as pitches,
  use_dh
from t join game using (season, game_id)
asof left join bats on bats.season = t.season and bats.game_id = t.game_id and bats.team = t.batting_team
  and bats.batting_order = t.next_slot and bats.event_seq <= t.event_seq
where is_pa
"""


def create_pitching_situation(con: duckdb.DuckDBPyConnection) -> None:
    """Create the table ``pitching_situation``: one row per completed plate appearance.

    ``next_batter_id`` is who is due up according to the lineup. ``lead`` is the fielding team's,
    ``pitches`` is null unless known for every plate appearance of the pitcher in this game.
    """
    con.execute(_SQL)
