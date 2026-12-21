"""State engine: replayed games must agree with Retrosheet's own Game Logs."""

import glob
import os
from pathlib import Path

import pytest

from baseball.retro import EventFile, replay
from baseball.retro.gamelog import read_gamelog
from baseball.retro.validate import compare, parse_line_score, validate_files

FIXTURES = Path(__file__).parent / "fixtures" / "retrosheet"
ROWS = {r.game_id: r for r in read_gamelog(FIXTURES / "gamelogs.csv")}
GAMES = [g for p in sorted(FIXTURES.glob("*.EV?")) for g in EventFile.read(p).games]


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.id)
def test_fixture_game_agrees_with_game_log(game):
    rep = replay(game)
    assert rep.anomalies == []
    assert compare(rep, ROWS[game.id]) == []


def test_every_fixture_has_a_game_log_row():
    assert {g.id for g in GAMES} == set(ROWS)


def test_line_score_parsing():
    assert parse_line_score("010(10)02x") == {1: 0, 2: 1, 3: 0, 4: 10, 5: 0, 6: 2}
    assert parse_line_score("000100000") == {i: (1 if i == 4 else 0) for i in range(1, 10)}
    assert parse_line_score("00000000(12)") == {**{i: 0 for i in range(1, 9)}, 9: 12}
    assert 4 not in parse_line_score("000x")


def test_extra_inning_runner_is_placed_even_after_substitution_markers():
    game = next(g for g in GAMES if g.id == "ANA202008010")
    rep = replay(game)
    assert rep.anomalies == []
    first_extra = next(s for s in rep.steps if s.state.inning == 10 and s.event.basic != "NP")
    assert first_extra.state.runners[1] == "brega001"


def test_starter_who_also_pitches_does_not_confuse_the_lineup():
    game = next(g for g in GAMES if g.id == "ANA202204070")
    rep = replay(game)
    assert rep.anomalies == []
    # the Angels are at home, so they field while the visitors (team 0) bat
    assert "ohtas001" in {s.state.pitcher for s in rep.steps if s.state.team == 0}


@pytest.mark.skipif(
    not (os.environ.get("RETROSHEET_EVENTS") and os.environ.get("RETROSHEET_GAMELOG")),
    reason="set RETROSHEET_EVENTS (a directory of event files) and RETROSHEET_GAMELOG (the same season's game log)",
)
def test_whole_season_agrees_with_game_log():
    paths = sorted(glob.glob(os.environ["RETROSHEET_EVENTS"] + "/*.EV[ANFR]"))
    summary, details, games = validate_files(paths, os.environ["RETROSHEET_GAMELOG"])
    assert games > 0
    summary.pop("no_gamelog_row", None)  # e.g. Negro league files have no game log
    assert not summary, (dict(summary), list(details.items())[:5])
