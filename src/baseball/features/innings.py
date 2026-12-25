"""The rest of a half-inning: how it develops, and what is known when it is predicted (ADR 0022).

A *state* is outs x 8 + runners (1 first, 2 second, 4 third), as it is right after a plate appearance
or when the half-inning starts. END means three outs.
"""

from __future__ import annotations

import duckdb
import numpy as np

from baseball.features.matchup import MATCHUP, OUTCOME, PA_OUTCOMES
from baseball.features.player_record import FEATURES
from baseball.warehouse import RULES

STATES = 24
END = STATES
MAX_RUNS = 4  # that score in one step

_BASES = "(runner_1b is not null)::int + 2 * (runner_2b is not null)::int + 4 * (runner_3b is not null)::int"
# the home half from the ninth inning on stops when the home team leads, so it says little about scoring
_CUT_SHORT = "(inning >= 9 and batting_team = 1)"

_TRANSITIONS = f"""
with e as (
  select season, game_id, event_seq, inning, batting_team, is_pa, runs, outs + outs_made as outs_after,
    outs * 8 + {_BASES} as state, {OUTCOME} as outcome
  from event where season between ? and ? and not {_CUT_SHORT}
), f as (
  select *, lead(state) over half as next_state, count(*) filter (is_pa) over earlier as nth
  from e window half as (partition by season, game_id, inning, batting_team order by event_seq),
    earlier as (partition by season, game_id, inning, batting_team order by event_seq
      rows between unbounded preceding and 1 preceding)
), step as (  -- all events up to and including the end of the nth plate appearance
  select season, game_id, inning, batting_team, nth, arg_min(state, event_seq) as state, sum(runs) as runs,
    bool_or(is_pa) as is_pa, arg_max(outcome, event_seq) as outcome,
    case when max(outs_after) >= 3 then {END} else arg_max(coalesce(next_state, -1), event_seq) end as next_state
  from f group by all
)
select state, case when is_pa then outcome else {len(PA_OUTCOMES)} end as outcome, next_state,
  least(runs, {MAX_RUNS}) as runs, count(*) as n
from step where next_state >= 0 and (is_pa or next_state = {END}) group by all
"""


def run_transitions(con: duckdb.DuckDBPyConnection, first_season: int, last_season: int) -> np.ndarray:
    """What followed each outcome, as counted in these seasons.

    Shape (STATES, outcomes + 1, STATES + 1, MAX_RUNS + 1). For an outcome the entries add up to one; the
    last "outcome" is a half-inning that ends without another completed plate appearance, and its entries add
    up to the probability of that. Steals, wild pitches and the like are part of the step they happen in.
    """
    counts = np.zeros((STATES, len(PA_OUTCOMES) + 1, STATES + 1, MAX_RUNS + 1))
    for state, outcome, after, runs, n in con.execute(_TRANSITIONS, [first_season, last_season]).fetchall():
        counts[state, outcome, after, runs] = n
    total = counts.sum(axis=(2, 3), keepdims=True)
    if (total[:, :-1] == 0).any():
        raise ValueError("some outcome never happened in some state: count over more seasons")
    out = counts / np.maximum(total, 1)
    out[:, -1] = counts[:, -1] / total.sum(axis=1)
    return out


_POINTS = f"""
create or replace temp table inning_point as
with total as (
  select season, game_id, inning, batting_team, arg_min({_BASES}, event_seq) as first_bases, sum(runs) as runs
  from event where season between $first and $last group by all
), half as (
  select *, row_number() over (partition by season, game_id, batting_team order by inning) as nth from total
), after as (
  select season, game_id, inning, batting_team, event_seq,
    sum(runs) over (partition by season, game_id, inning, batting_team order by event_seq
      rows between 1 following and unbounded following) as runs_later
  from event where season between $first and $last
)
select row_number() over (order by s.season, s.game_id, s.event_seq) as id,
  s.season, s.game_id, s.event_seq, s.pitcher_id, s.batting_team, s.next_slot, s.inning_over,
  case when s.inning_over then n.inning else s.inning end as inning,
  case when s.inning_over then n.first_bases
    else s.outs * 8 + s.on_1b::int + 2 * s.on_2b::int + 4 * s.on_3b::int end as state,
  s.lead, s.batters_faced, s.runs_allowed,
  case when s.inning_over then n.runs else coalesce(a.runs_later, 0) end as runs
from pitching_situation s
join after a using (season, game_id, event_seq)
join half h on h.season = s.season and h.game_id = s.game_id and h.batting_team = s.batting_team and h.inning = s.inning
left join half n on n.season = h.season and n.game_id = h.game_id and n.batting_team = h.batting_team and n.nth = h.nth + 1
where hash(s.game_id) % 100 < $percent and ($game is null or s.game_id = $game) and (not s.inning_over or n.inning is not null)
  and ($walk_offs or not (case when s.inning_over then n.inning else s.inning end >= 9 and s.batting_team = 1))
"""


def load_innings(
    con: duckdb.DuckDBPyConnection,
    first_season: int,
    last_season: int,
    percent: int = 100,
    walk_offs: bool = False,
    game: str | None = None,
    rules: dict[str, bool] | None = None,
) -> dict[str, np.ndarray]:
    """Every moment after a plate appearance, with what is left of the inning; needs ``create_matchups``
    and ``create_pitching_situation``.

    When the inning is over the moment belongs to the same team's next inning in the field. Arrays:
    ``pitcher`` (n x FEATURES), ``batters`` (n x 9 x FEATURES, in the order they are due up), ``league``,
    ``matchup`` (n x MATCHUP; hands of the pitcher, the rest as it is for the first batter), ``hands``
    (n x 9 x left, switch), ``state``, ``runs`` (that scored in the rest of the inning, whoever pitched),
    ``usual_batters`` (how many the pitcher faces in a game like this), ``started`` (he is the
    starter) and keys. ``percent`` takes a sample of the games, ``game`` a single one. Home halves from the ninth on are left out unless ``walk_offs``:
    their ``runs`` are cut short by the winning run, so they cannot be compared with a prediction.

    One array of bool per name in ``RULES``: whether the game is played by that rule. That is as it was in the league
    and season, unless ``rules`` turns it on or off, e.g. ``{"three_batter_minimum": False}``.
    """
    if unknown := set(rules or ()) - set(RULES):
        raise ValueError(f"unknown rules: {sorted(unknown)}")
    con.execute(_POINTS, {"first": first_season, "last": last_season, "percent": percent, "walk_offs": walk_offs, "game": game})
    keys = ("id", "season", "game_id", "event_seq", "pitcher_id", "batting_team", "inning_over", "state", "runs")
    out = _numpy(con, f"select {', '.join(keys)} from inning_point order by id")
    rates = ", ".join(f"l_{o}::float" for o in PA_OUTCOMES)
    records = ", ".join(f"p.{f}::float" for f in FEATURES)
    situation = {
        "pitcher_left": "throws = 'L'", "batter_left": "0", "batter_switch": "0", "outs": "state // 8",
        "on_1b": "state & 1", "on_2b": "(state >> 1) & 1", "on_3b": "(state >> 2) & 1", "inning": "inning",
        "lead": "lead", "batters_faced": "batters_faced", "runs_allowed": "runs_allowed", "bats_at_home": "batting_team",
    }  # fmt: skip
    columns = ", ".join(f"({situation[m]})::float" for m in MATCHUP)
    joined = """from inning_point i join game g using (season, game_id) left join league_rate using (season, league)
        left join pitcher_asof p on p.season = i.season and p.game_id = i.game_id and p.person_id = i.pitcher_id
        left join person on person.id = i.pitcher_id order by i.id"""
    role = _matrix(
        con,
        """select u.batters::float, u.started::float from inning_point i left join usual_batters u
           on u.season = i.season and u.game_id = i.game_id and u.batting_team = i.batting_team and u.pitcher_id = i.pitcher_id
           order by i.id""",
    )
    in_force = ", ".join(f"coalesce(bool_or(rule = '{name}'), false)::int" for name in RULES)
    played = _matrix(
        con,
        f"""select {in_force} from inning_point i join game g using (season, game_id)
            left join league_rule r on r.season = i.season and r.league = g.league group by i.id order by i.id""",
    )
    for k, name in enumerate(RULES):
        choice = (rules or {}).get(name)
        out[name] = played[:, k] == 1 if choice is None else np.full(len(played), choice)
    out["usual_batters"], out["started"] = role[:, 0], role[:, 1] == 1
    out["league"] = _matrix(con, f"select {rates} {joined}")
    out["pitcher"] = _matrix(con, f"select {records} {joined}")
    out["matchup"] = _matrix(con, f"select {columns.replace('(state', '(i.state')} {joined}")
    batters = _matrix(
        con,
        f"""with due as (
              select id, k, i.season, i.game_id, batting_team, event_seq, (next_slot - 1 + k) % 9 + 1 as slot
              from inning_point i, range(9) t(k)
            ), bats as (
              select season, game_id, team, batting_order, event_seq, arg_max(person_id, entry_seq) as person_id
              from lineup where batting_order > 0 and season between {int(first_season)} and {int(last_season)} group by all
            )
            select (bats = 'L')::float, (bats = 'B')::float, {records.replace("p.", "b.")}
            from due asof left join bats on bats.season = due.season and bats.game_id = due.game_id
              and team = batting_team and batting_order = slot and bats.event_seq <= due.event_seq
            left join batter_asof b on b.season = due.season and b.game_id = due.game_id and b.person_id = bats.person_id
            left join person on person.id = bats.person_id order by due.id, due.k""",
    ).reshape(len(out["state"]), 9, -1)
    out["hands"], out["batters"] = batters[..., :2], batters[..., 2:]
    known = ~np.isnan(out["league"][:, 0]) & ~np.isnan(out["batters"][..., 0]).any(axis=1)
    return {name: values[known] for name, values in out.items()}


def load_alternatives(
    con: duckdb.DuckDBPyConnection, innings: dict[str, np.ndarray], least_available: float = 0.5
) -> dict[str, np.ndarray]:
    """Everybody who could take over at the moments of the last ``load_innings``.

    ``moment`` is the row in ``innings``, ``pitcher_id`` who it is, ``pitcher`` his record (FEATURES),
    ``pitcher_left`` his hand and ``usual_batters`` how many he faces when he relieves. The current pitcher and whoever has already left the game are not in it,
    nor who is less likely than ``least_available`` to be fit to pitch today (see ``create_bullpen``); 0 keeps everybody.
    """
    records = ", ".join(f"p.{f}::float" for f in FEATURES)
    source = f"""from inning_point i
        join bullpen b on b.season = i.season and b.game_id = i.game_id and b.batting_team = i.batting_team
        join pitcher_asof p on p.season = i.season and p.game_id = i.game_id and p.person_id = b.pitcher_id
        left join (select season, game_id, batting_team, pitcher_id, min(event_seq) as entered from event group by all) e
          on e.season = i.season and e.game_id = i.game_id and e.batting_team = i.batting_team and e.pitcher_id = b.pitcher_id
        left join person on person.id = b.pitcher_id
        where (entered is null or entered > i.event_seq) and b.available >= {float(least_available)} order by i.id, b.pitcher_id"""
    out = _numpy(con, f"select i.id, b.pitcher_id {source}")
    values = _matrix(con, f"select (throws = 'L')::float, b.batters::float, {records} {source}")
    ids = out.pop("id")
    row = np.minimum(np.searchsorted(innings["id"], ids), len(innings["id"]) - 1)
    known = innings["id"][row] == ids
    out |= {"moment": row, "pitcher_left": values[:, 0], "usual_batters": values[:, 1], "pitcher": values[:, 2:]}
    return {name: v[known] for name, v in out.items()}


def _numpy(con: duckdb.DuckDBPyConnection, sql: str) -> dict[str, np.ndarray]:
    return {name: np.asarray(values) for name, values in con.execute(sql).fetchnumpy().items()}


def _matrix(con: duckdb.DuckDBPyConnection, sql: str) -> np.ndarray:
    columns = con.sql(sql).to_arrow_table().columns
    return np.column_stack([c.to_numpy().astype("float32") for c in columns])
