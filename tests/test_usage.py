"""ADR 0013: a season is described by the previous season of the same league."""

import duckdb
import pytest

from baseball.features import create_pitcher_usage


@pytest.fixture
def usage():
    con = duckdb.connect()
    con.execute("create table game (season int, game_id text, league text)")
    con.execute(
        "create table event (season int, game_id text, event_seq int, batting_team int, pitcher_id text, is_pa bool)"
    )
    games = {
        (2000, "A", "AL"): ["a", "a", "a", "b"],  # one change in three labelled plate appearances
        (2000, "N", "NL"): ["c", "c"],
        (2001, "B", "AL"): ["a", "b", "c"],
    }
    for (season, gid, league), pitchers in games.items():
        con.execute("insert into game values (?, ?, ?)", [season, gid, league])
        for seq, pitcher in enumerate(pitchers):
            con.execute("insert into event values (?, ?, ?, 0, ?, true)", [season, gid, seq, pitcher])
    create_pitcher_usage(con)
    rows = con.execute("select season, league, change_rate, starter_batters, pitchers_per_game from pitcher_usage")
    return {(s, lg): values for s, lg, *values in rows.fetchall()}


def test_a_season_gets_the_previous_season_of_its_own_league(usage):
    assert usage[2001, "AL"] == [pytest.approx(1 / 3), 3, 2]
    assert usage[2001, "NL"] == [0, 2, 1]
    assert usage[2002, "AL"] == [1, 1, 3]


def test_no_row_without_a_previous_season(usage):
    assert set(usage) == {(2001, "AL"), (2001, "NL"), (2002, "AL")}
