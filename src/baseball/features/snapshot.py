"""Everything a prediction needs from the warehouse, as known on the morning of one day (ADR 0039).

Made from the same definitions as the training data: the warehouse is cut off before that day, and the bullpens are
those of a game that every team would play on it.
"""

from __future__ import annotations

import datetime as dt

import duckdb
import numpy as np

from baseball.features.asof import HALF_LIFE_DAYS, league_means
from baseball.features.bullpen import create_bullpen
from baseball.features.player_record import COUNTS, FEATURES, KINDS, create_player_game_records
from baseball.warehouse import RULES

USUAL_GAMES = 10  # as in usual_batters


def create_snapshot(con: duckdb.DuckDBPyConnection, date: dt.date) -> dict[str, np.ndarray]:
    """Arrays about players (``player_*``, sorted by ``player_id``), leagues, teams and bullpens.

    Everybody in ``person`` is in it, so that a debut can be looked up; ``player_season``, his last one, is 0 before that.

    ``player_batter`` and ``player_pitcher`` hold the decayed COUNTS of the games before ``date``; pull them towards
    ``league_mean`` with ``shrink``. ``player_starts`` and ``player_relieves`` are how many batters he faces on average in his
    last games in that role, nan without any; ``usual_role`` is the average of relievers and starters to use then.
    ``bullpen_available`` is not filtered. ``newest_game`` is the last one in the warehouse, on or after ``date`` if that is past. The connection is of no use for anything else afterwards.
    """
    con.execute(f"create or replace temp view game as select * from memory.main.game where date < date '{date}'")
    con.execute("create or replace temp view event as select e.* from memory.main.event e semi join game using (season, game_id)")
    con.execute("create or replace temp view lineup as select l.* from memory.main.lineup l semi join game using (season, game_id)")
    season, last = con.execute("select max(season), max(date) from game").fetchone()
    if last is None:
        raise ValueError(f"no games before {date}")
    newest = con.execute("select max(date) from memory.main.game").fetchone()[0]
    out = {"date": np.array(str(date)), "last_game": np.array(str(last)), "newest_game": np.array(str(newest))}

    create_player_game_records(con)
    con.execute(
        """create or replace temp table seen as
           select person_id, arg_max(case when team = 0 then visitor else home end, (date, number)) as team, max(season) as season
           from lineup join game using (season, game_id) group by all"""
    )
    people = con.execute(
        """select coalesce(id, person_id) as id, coalesce(usename || ' ' || lastname, id, person_id) as name, coalesce(bats, '') as bats,
             coalesce(throws, '') as throws, coalesce(team, '') as team, coalesce(season, 0) as season
           from seen full join person on id = person_id order by 1"""
    ).fetchnumpy()
    out |= {f"player_{k}": np.asarray(v) if k == "season" else np.asarray(v).astype(str) for k, v in people.items()}
    ids = out["player_id"]
    decayed = ", ".join(f"sum({c} * 0.5 ** (date_diff('day', date, date '{date}') / {HALF_LIFE_DAYS}))" for c in COUNTS)
    for kind in KINDS:
        rows = con.execute(
            f"select person_id, {decayed} from {kind}_game_record join game using (season, game_id) group by 1"
        ).fetchall()
        counts = np.zeros((len(ids), len(COUNTS)))
        counts[np.searchsorted(ids, [r[0] for r in rows])] = np.array([r[1:] for r in rows], dtype=float)
        out[f"player_{kind}"] = counts

    # a new year may have no games yet: its leagues and rules are taken to be those of the last season
    con.execute(
        """create or replace temp table appearance as
           with thrown as (
             select season, game_id, batting_team, pitcher_id, min(event_seq) as entered, count(*) filter (is_pa) as batters
             from event group by all
           )
           select t.season, pitcher_id, batters, date, number, entered = min(entered) over (partition by t.season, t.game_id, batting_team) as started
           from thrown t join game using (season, game_id)"""
    )
    usual = np.full((2, len(ids)), np.nan)
    for person, started, batters in con.execute(
        f"""select pitcher_id, started, avg(batters) from (
              select *, row_number() over (partition by pitcher_id, started order by date desc, number desc) as nth from appearance)
            where nth <= {USUAL_GAMES} group by all"""
    ).fetchall():
        usual[int(started), np.searchsorted(ids, person)] = batters
    out["player_relieves"], out["player_starts"] = usual
    role = dict(con.execute("select started, avg(batters) from appearance where season = ? group by 1", [date.year - 1]).fetchall())
    out["usual_role"] = np.array([role.get(False, 5), role.get(True, 25)], dtype=float)

    leagues = [r[0] for r in con.execute("select distinct league from game where season >= ? - 1 order by 1", [season]).fetchall()]
    means = league_means(con)
    out["league"] = np.array(leagues)
    out["league_mean"] = np.array([means.get((date.year, name), np.full(len(FEATURES), np.nan)) for name in leagues])
    rules = set(con.execute("select league, rule from league_rule where season = (select max(season) from league_rule where season <= ?)", [date.year]).fetchall())
    out["league_rule"] = np.array([[(name, rule) in rules for rule in RULES] for name in leagues])
    # early in a season a team may not have played at home yet, so the season before counts too; its league is that of its home games
    teams = con.execute(
        """select team, coalesce(arg_max(league, date), '') from (
             select home as team, league, date from game where season >= $s - 1 union all select visitor, null, date from game where season >= $s - 1)
           group by 1 order by 1""",
        {"s": season},
    ).fetchall()
    out["team"], out["team_league"] = np.array([t[0] for t in teams]), np.array([t[1] for t in teams])

    # the bullpens, from a game of every team in every league on that day
    con.execute("create or replace temp table today (game_id text, league text, home text)")
    con.executemany("insert into today values (?, ?, ?)", [[f"{t}|{name}", name, t] for t in out["team"].tolist() for name in leagues])
    con.execute("create or replace temp table event_before as select * from event where season >= (select max(season) from event) - 4")
    con.execute("create or replace temp table game_before as select * from game where season >= (select max(season) from game) - 4")
    con.execute(
        f"""create or replace temp view game as select * from game_before union all by name
            select game_id, league, date '{date}' as date, 0 as number, '' as visitor, home, {date.year} as season from today"""
    )
    con.execute(
        f"""create or replace temp view event as select * from event_before union all by name
            select game_id, 0 as event_seq, 0 as batting_team, '' as pitcher_id, false as is_pa, {date.year} as season from today"""
    )
    create_bullpen(con)
    rows = con.execute(
        "select home, league, pitcher_id, batters, available from bullpen join today using (game_id) order by 1, 2, 3"
    ).fetchall()
    for i, name in enumerate(("team", "league", "pitcher", "batters", "available")):
        out[f"bullpen_{name}"] = np.array([r[i] for r in rows], dtype=float if i > 2 else str)
    return out
