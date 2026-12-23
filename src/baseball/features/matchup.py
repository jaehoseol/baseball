"""What is known before a pitcher faces a batter, and how it ended (ADR 0021). This is its only definition."""

from __future__ import annotations

import duckdb
import numpy as np
import pyarrow as pa

from baseball.features.asof import create_asof_records, league_means
from baseball.features.player_record import FEATURES, OUTCOMES

PA_OUTCOMES = (*OUTCOMES, "other")  # the first features of a record are the rates of exactly these
MATCHUP = (
    "pitcher_left", "batter_left", "batter_switch",
    "outs", "on_1b", "on_2b", "on_3b", "inning", "lead", "batters_faced", "runs_allowed", "bats_at_home",
)  # fmt: skip

# index into PA_OUTCOMES
OUTCOME = """case result when 'K' then 0 when 'W' then 1 when 'HP' then 2 when 'S' then 3 when 'D' then 4 when 'DGR' then 4
    when 'T' then 5 when 'HR' then 6 else 7 end"""

_SQL = f"""
create or replace temp view matchup as
with e as (
  select *, count(*) filter (is_pa) over before as faced, sum(runs) over before as allowed
  from event window before as (partition by season, game_id, batting_team, pitcher_id order by event_seq
    rows between unbounded preceding and 1 preceding)
)
select e.season, e.game_id, event_seq, pitcher_id, batter_id, league,
  {OUTCOME} as outcome,
  p.throws = 'L' as pitcher_left, b.bats = 'L' as batter_left, b.bats = 'B' as batter_switch,
  outs, runner_1b is not null as on_1b, runner_2b is not null as on_2b, runner_3b is not null as on_3b, inning,
  case when batting_team = 0 then e.score_home - e.score_visitor else e.score_visitor - e.score_home end as lead,
  coalesce(faced, 0) as batters_faced, coalesce(allowed, 0) as runs_allowed, batting_team = 1 as bats_at_home
from e join game using (season, game_id)
left join person p on p.id = pitcher_id left join person b on b.id = batter_id
where is_pa and not is_ibb
"""


def create_matchups(con: duckdb.DuckDBPyConnection) -> None:
    """Create the view ``matchup``, one row per plate appearance, and everything ``load_matchups`` needs.

    Intentional walks are left out: they are a decision, not a result. ``lead`` is the fielding team's.
    ``outcome`` is an index into PA_OUTCOMES.
    """
    create_asof_records(con)
    con.execute(_SQL)
    keys, rates = zip(*league_means(con).items(), strict=True)
    table = {"season": [k[0] for k in keys], "league": [k[1] for k in keys]}
    table |= {f"l_{o}": np.array(rates)[:, i] for i, o in enumerate(PA_OUTCOMES)}
    con.register("league_rate_rows", pa.table(table))
    con.execute("create or replace temp table league_rate as select * from league_rate_rows")
    con.unregister("league_rate_rows")


def load_matchups(con: duckdb.DuckDBPyConnection, first_season: int, last_season: int) -> dict[str, np.ndarray]:
    """Arrays with one row per plate appearance, in order of season, nan where unknown:

    ``pitcher`` and ``batter`` (FEATURES before the game), ``league`` (rates of PA_OUTCOMES in the
    previous season), ``matchup`` (MATCHUP), ``outcome`` and ``season``. Leagues without a previous season
    are left out.
    """
    parts = [_load(con, s, min(s + 7, last_season)) for s in range(first_season, last_season + 1, 8)]  # to save memory
    return {name: np.concatenate([part.pop(name) for part in parts]) for name in list(parts[0])}


def _load(con: duckdb.DuckDBPyConnection, first_season: int, last_season: int) -> dict[str, np.ndarray]:
    groups = {
        "pitcher": [f"p.{f}" for f in FEATURES],
        "batter": [f"b.{f}" for f in FEATURES],
        "league": [f"l_{o}" for o in PA_OUTCOMES],
        "matchup": [f"m.{x}" for x in MATCHUP],
    }
    columns = [f"{c}::float as {g}_{i}" for g, cs in groups.items() for i, c in enumerate(cs)]
    rows = con.execute(
        f"""select m.season, outcome, {", ".join(columns)} from matchup m
            join league_rate using (season, league)
            join pitcher_asof p on p.season = m.season and p.game_id = m.game_id and p.person_id = pitcher_id
            join batter_asof b on b.season = m.season and b.game_id = m.game_id and b.person_id = batter_id
            where m.season between ? and ? order by m.season, m.game_id, event_seq""",
        [first_season, last_season],
    ).fetchnumpy()
    out = {"season": np.asarray(rows.pop("season")), "outcome": np.asarray(rows.pop("outcome")).astype("int64")}
    for name, cs in groups.items():
        out[name] = np.empty((len(out["season"]), len(cs)), dtype="float32")
        for i in range(len(cs)):
            out[name][:, i] = np.ma.filled(rows.pop(f"{name}_{i}"), np.nan)
    return out
