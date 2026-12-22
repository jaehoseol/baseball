"""Engine rules found while matching the Game Logs, each on a tiny made-up game."""

import pytest

from baseball.retro import EventFile, replay
from baseball.retro.eventfile import Game

_FIELD = [2, 3, 4, 5, 6, 7, 8, 9, 1]  # no DH: the pitcher bats ninth


def make_game(plays: list[str]) -> Game:
    lines = ["id,TST200001010", "info,visteam,AAA", "info,hometeam,BBB", "info,usedh,false"]
    for team in (0, 1):
        for order in range(1, 10):
            lines.append(f'start,t{team}p{order:03d},"Player {team}{order}",{team},{order},{_FIELD[order - 1]}')
    batter = iter(f"t0p{n:03d}" for n in range(1, 10))
    for play in plays:
        lines.append(f"play,1,0,{next(batter)},??,,{play}")
    return EventFile.parse(("\r\n".join(lines) + "\r\n").encode("latin-1")).games[0]


def run(*plays: str):
    rep = replay(make_game(list(plays)))
    return rep, rep.totals.counts[0]


def test_walk_pushes_forced_runners():
    # three runners on base after the walk; the grand slam proves none of them was lost or doubled up
    rep, _ = run("S8", "S7.1-2", "W", "HR")
    assert rep.anomalies == []
    assert rep.totals.score(0) == 4


def test_forced_out_lets_batter_reach_and_pushes_the_runner_on_first():
    rep, _ = run("S8", "S7.1-2", "64(1)/FO")
    assert rep.anomalies == []
    assert rep.steps[-1].outs_made == 1


def test_home_run_scores_everyone():
    rep, c = run("S8", "HR/F7")
    assert rep.totals.score(0) == 2
    assert c["HR"] == 1 and c["H"] == 2


def test_error_in_the_only_fielding_group_cancels_the_out():
    rep, _ = run("S8", "S9.1X3(8E2)(E8)(UR)")
    assert rep.steps[-1].outs_made == 0


def test_error_elsewhere_in_the_play_leaves_the_out():
    rep, _ = run("S8", "FC6.1X3(6E4)(45)")
    assert rep.steps[-1].outs_made == 1


def test_error_group_before_the_putout_leaves_the_out():
    rep, _ = run("S8", "S9.1X3(E9)(95)")
    assert rep.steps[-1].outs_made == 1


def test_sacrifice_flag_written_twice_counts_once():
    _, c = run("T9", "9/SF/SF.3-H")
    assert c["SF"] == 1


def test_sacrifice_ending_in_a_double_play_is_not_a_gdp():
    _, c = run("S8", "54/SH/GDP.1X3(46)")
    assert c["GDP"] == 0 and c["SH"] == 1


def test_ground_ball_double_play_counts_as_gdp():
    _, c = run("S8", "64(1)3/GDP/G6")
    assert c["GDP"] == 1


def test_batter_double_play_modifier_counts_as_gdp():
    _, c = run("S8", "34(B)6(1)/BGDP")
    assert c["GDP"] == 1


def test_caught_stealing_counts_even_when_an_error_saves_the_runner():
    rep, c = run("S8", "CS2(2E6).1-2")
    assert c["CS"] == 1
    assert rep.steps[-1].outs_made == 0


def test_steal_written_inside_an_advance_counts():
    _, c = run("T9", "9/F.3-H(SBH)")
    assert c["SB"] == 1


def test_pickoff_whose_advance_repeats_the_base_is_still_an_out():
    rep, _ = run("D9", "PO2(165).2-2")
    assert rep.steps[-1].outs_made == 1


def test_unknown_event_is_reported_not_raised():
    rep, _ = run("ZZZ")
    assert any(a.startswith("unparsed_event") for a in rep.anomalies)


@pytest.mark.parametrize("play", ["S8", "D9", "T7", "HR", "W", "IW", "HP", "K", "43", "E6", "C"])
def test_each_plain_batter_event_is_understood(play):
    assert run(play)[0].anomalies == []
