"""ADR 0023: who could relieve in a game."""

import datetime as dt

import duckdb
import pytest

from baseball.features import create_bullpen, create_usual_batters


@pytest.fixture
def con():
    con = duckdb.connect()
    con.execute("create table game (season int, game_id text, date date, number int, home text, visitor text, league text default 'AL')")
    con.execute("create table event (season int, game_id text, batting_team int, pitcher_id text, event_seq int, is_pa bool default true)")
    return con


def play(con, gid, date, *pitchers, number=0, home="BOS", visitor="NYA"):
    """The pitchers of BOS in order of appearance; it is in the field while the visitor (or the home team) bats."""
    con.execute("insert into game (season, game_id, date, number, home, visitor) values (?, ?, ?, ?, ?, ?)", [date.year, gid, date, number, home, visitor])
    side = 0 if home == "BOS" else 1
    for i, p in enumerate(pitchers):
        con.execute("insert into event (season, game_id, batting_team, pitcher_id, event_seq) values (?, ?, ?, ?, ?)", [date.year, gid, side, p, i])


def bullpen(con, gid):
    create_bullpen(con)
    return {r[0] for r in con.execute("select pitcher_id from bullpen where game_id = ?", [gid]).fetchall()}


def test_relievers_of_the_last_ten_days_but_no_starters_and_nobody_from_the_future(con):
    play(con, "OLD", dt.date(2001, 6, 1), "ace", "long-ago")
    play(con, "A", dt.date(2001, 6, 10), "ace", "closer", home="NYA", visitor="BOS")
    play(con, "B", dt.date(2001, 6, 20), "two", "setup", number=1)
    play(con, "C", dt.date(2001, 6, 20), "three", "later", number=2)
    assert bullpen(con, "C") == {"closer", "setup"}  # not later, who had not relieved before
    assert bullpen(con, "B") == {"closer"}


def test_the_end_of_the_last_season_counts_only_in_the_first_days(con):
    play(con, "LAST", dt.date(2000, 9, 30), "ace", "veteran")
    play(con, "OPEN", dt.date(2001, 4, 1), "ace", "rookie")
    play(con, "DAY4", dt.date(2001, 4, 5), "ace")
    play(con, "DAY5", dt.date(2001, 4, 6), "ace")
    assert bullpen(con, "OPEN") == {"veteran"}
    assert bullpen(con, "DAY4") == {"veteran", "rookie"}
    assert bullpen(con, "DAY5") == {"rookie"}


def test_whoever_has_pitched_for_another_team_since_is_gone(con):
    def elsewhere(gid, date, *pitchers):
        play(con, gid, date, *pitchers, home="NYA", visitor="CHA")  # CHA is in the field

    play(con, "LAST", dt.date(2000, 9, 30), "ace", "gone", "unsigned", "stays")
    elsewhere("X", dt.date(2001, 4, 1), "other", "gone")
    play(con, "OPEN", dt.date(2001, 4, 1), "ace")
    play(con, "DAY2", dt.date(2001, 4, 2), "ace", "stays", "traded")
    elsewhere("Y", dt.date(2001, 4, 3), "other", "traded")
    play(con, "DAY4", dt.date(2001, 4, 4), "ace", "traded")  # back again, but nobody can know that before the game
    play(con, "DAY5", dt.date(2001, 4, 5), "ace")
    assert bullpen(con, "OPEN") == {"gone", "unsigned", "stays"}  # his first game elsewhere is on the same day
    assert bullpen(con, "DAY2") == {"unsigned", "stays"}
    assert bullpen(con, "DAY4") == {"unsigned", "stays"}
    assert bullpen(con, "DAY5") == {"unsigned", "stays", "traded"}


def test_whoever_did_not_pitch_after_such_work_last_season_is_not_available(con):
    def available(gid):
        return con.execute("select available from bullpen where game_id = ? and pitcher_id = 'r'", [gid]).fetchone()[0]

    # last season's reliever pitches every third day
    for i in range(120):
        day = dt.date(2000, 5, 1) + dt.timedelta(i)
        play(con, f"X{i}", day, *(["ace", "old"] if i % 3 == 0 else ["ace"]))
    play(con, "A", dt.date(2001, 6, 1), "ace", "r")
    play(con, "B", dt.date(2001, 6, 2), "ace")
    play(con, "C", dt.date(2001, 6, 3), "ace")
    play(con, "D", dt.date(2001, 6, 4), "ace")
    play(con, "E", dt.date(2001, 6, 9), "ace")
    create_bullpen(con)
    assert [available(g) for g in "BCDE"] == [0, 0, 1, 1]
    # nothing is known before the first season
    assert con.execute("select min(available) from bullpen where season = 2000").fetchone() == (1,)


def test_usual_batters_by_role_and_only_from_earlier_games(con):
    def usual(gid, p):
        return con.execute("select batters from usual_batters where game_id = ? and pitcher_id = ?", [gid, p]).fetchone()[0]

    play(con, "A", dt.date(2001, 6, 1), "p", "p", "p", "r")
    play(con, "B", dt.date(2001, 6, 2), "x", "p")
    play(con, "C", dt.date(2001, 6, 3), "p", "r", "r")
    create_usual_batters(con)
    assert usual("C", "p") == 3  # his start, not his relief
    assert usual("C", "r") == 1
    assert usual("A", "p") == 25 and usual("A", "r") == 5  # nothing known yet
