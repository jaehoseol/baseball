"""ADR 0016: only earlier games, halved every year, pulled towards last season's league."""

import datetime as dt

import duckdb
import numpy as np
import pytest

from baseball.features import create_asof_records
from baseball.features.asof import PRIOR_PA


@pytest.fixture
def con():
    con = duckdb.connect()
    con.execute("create table game (season int, game_id text, league text, date date, number int, home text, visitor text)")
    con.execute("create table lineup (season int, game_id text, person_id text, batting_order int)")
    con.execute(
        "create table event (season int, game_id text, event_seq int default 0, batting_team int default 0, batter_id text, pitcher_id text, "
        "result text, pitches text, is_pa bool)"
    )
    return con


def add(con, gid, date, batter, results, number=0, pitches="X"):
    con.execute("insert into game values (?, ?, 'AL', ?, ?, 'H', 'V')", [date.year, gid, date, number])
    for result in results:
        con.execute("insert into event (season, game_id, batter_id, pitcher_id, result, pitches, is_pa) values (?, ?, ?, 'p', ?, ?, true)", [date.year, gid, batter, result, pitches])


def asof(con, gid, columns="weight, hr, k"):
    return con.execute(f"select {columns} from batter_asof where game_id = ?", [gid]).fetchone()


def test_weight_halves_every_year_and_the_league_fills_the_rest(con):
    day = dt.date(2001, 5, 1)
    add(con, "OLD", day, "b", ["HR", "OUT"])  # league of 2001: hr 1/2
    add(con, "NEW", day + dt.timedelta(365), "b", ["K"])
    create_asof_records(con)
    m = PRIOR_PA["batter"]
    weight, hr, k = asof(con, "NEW")
    assert weight == pytest.approx(1)  # two plate appearances a year ago
    assert hr == pytest.approx((0.5 + m["hr"] * 0.5) / (1 + m["hr"]))
    assert k == 0


def test_the_game_itself_and_later_games_are_not_used(con):
    add(con, "PRE", dt.date(2000, 5, 1), "other", ["OUT"] * 4)
    add(con, "A", dt.date(2001, 5, 1), "b", ["HR"] * 4)
    add(con, "B", dt.date(2001, 5, 2), "b", ["HR"] * 4)
    create_asof_records(con)
    assert asof(con, "A") == (0, 0, 0)  # a debut is the league's previous season
    assert asof(con, "B")[0] == pytest.approx(4, rel=0.01) and asof(con, "B")[1] > 0


def test_the_second_game_of_a_day_knows_the_first(con):
    add(con, "PRE", dt.date(2000, 5, 1), "other", ["OUT"])
    add(con, "Z1", dt.date(2001, 5, 1), "b", ["HR"], number=1)
    add(con, "A2", dt.date(2001, 5, 1), "b", ["HR"], number=2)
    create_asof_records(con)
    assert (asof(con, "Z1")[0], asof(con, "A2")[0]) == (0, 1)


def test_unknown_without_a_previous_season_or_without_pitch_data(con):
    add(con, "A", dt.date(2000, 5, 1), "b", ["OUT"], pitches=None)
    add(con, "B", dt.date(2001, 5, 1), "b", ["OUT"], pitches="BX")
    create_asof_records(con)
    assert asof(con, "A", "hr, pitches_per_pa") == (None, None)
    assert asof(con, "B", "hr, pitches_per_pa") == (0, None)


def test_rates_still_add_up_to_one(con):
    add(con, "PRE", dt.date(2000, 5, 1), "other", ["OUT", "K", "S", "HR", "W", "D", "T", "HP"])
    add(con, "A", dt.date(2001, 5, 1), "b", ["HR", "K"])
    add(con, "B", dt.date(2001, 5, 2), "b", ["K"])
    create_asof_records(con)
    rates = asof(con, "B", "k, bb, hbp, single, double, triple, hr, other")
    assert np.sum(rates) == pytest.approx(1)


def test_a_batter_who_never_came_to_bat_has_a_record_too(con):
    add(con, "PRE", dt.date(2000, 5, 1), "other", ["OUT"])
    add(con, "A", dt.date(2001, 5, 1), "b", ["HR"])
    add(con, "B", dt.date(2001, 5, 1), "other", ["OUT"], number=2)
    con.execute("insert into lineup values (2001, 'B', 'b', 7), (2001, 'B', 'other', 1), (2001, 'B', 'p', 0)")
    create_asof_records(con)
    rows = con.execute("select person_id, weight from batter_asof where game_id = 'B' order by 1").fetchall()
    assert [r[0] for r in rows] == ["b", "other"] and rows[0][1] == 1
