"""Runs in the rest of an inning: the chain itself, and the counts and moments it is fed with."""

import duckdb
import numpy as np
import pytest

from baseball.features import END, FEATURES, MATCHUP, MAX_RUNS, PA_OUTCOMES, STATES, create_matchups
from baseball.features import create_pitching_situation, load_alternatives, load_innings, run_transitions
from baseball.features.innings import _TRANSITIONS
from baseball.retro import EventFile
from baseball.warehouse.extract import extract
from baseball.warehouse.schema import SEASON_TABLES

GAME = """id,{home}{year}04010
version,2
info,visteam,NYA
info,hometeam,{home}
info,date,{year}/04/01
info,number,0
info,usedh,true
{starters}
play,1,0,v1,00,X,S8
play,1,0,v2,00,.,SB2
play,1,0,v2,00,.X,HR/9.2-H
play,1,0,v3,00,X,8
play,1,0,v4,00,X,W
play,1,0,v5,00,X,8
play,1,0,v6,00,X,8
play,1,1,h1,00,X,8
play,1,1,h2,00,X,8
play,1,1,h3,00,X,8
sub,pinch,"P",0,7,11
play,2,0,pinch,00,X,HR/9
play,2,0,v8,00,X,8
play,2,0,v9,00,X,8
play,2,0,v1,00,X,8
"""
S, HR, BB, OTHER = (PA_OUTCOMES.index(x) for x in ("single", "hr", "bb", "other"))


@pytest.fixture
def con():
    con = duckdb.connect()
    lines = []
    for team, prefix in ((0, "v"), (1, "h")):
        lines += [f'start,{prefix}{i},"{prefix}{i}",{team},{i},{i + 1}' for i in range(1, 9)]
        lines += [f'start,{prefix}9,"{prefix}9",{team},9,10', f'start,{prefix}p,"{prefix}p",{team},0,1']
    for name in ("game", "event", "lineup"):
        empty = SEASON_TABLES[name].empty_table()  # noqa: F841 - read by duckdb
        con.execute(f"create table {name} as select *, 2000 as season from empty")
    for year in (2000, 2001):
        text = GAME.format(starters="\n".join(lines), home="BOS", year=year)
        tables = extract(EventFile.parse(text.replace("\n", "\r\n").encode()).games[0], "BOS.EVA", "AL")
        for name in ("game", "event", "lineup"):
            marks = ", ".join("?" * len(SEASON_TABLES[name]))
            con.executemany(f"insert into {name} values ({marks}, {year})", tables[name])
    con.execute("create table person (id text, bats text, throws text)")
    con.execute("create table league_rule as select 2001 as season, 'AL' as league, 'three_batter_minimum' as rule")
    con.execute("insert into person values ('hp', 'R', 'L'), ('v7', 'B', 'R'), ('v8', 'L', 'R')")
    create_matchups(con)
    create_pitching_situation(con)
    return con


def test_steps_run_from_one_plate_appearance_to_the_next(con):
    steps = {tuple(r[:4]): r[4] for r in con.execute(_TRANSITIONS, [2000, 2000]).fetchall()}
    first = 1  # state: runner on first, nobody out
    assert steps[0, S, first, 0] == 1
    assert steps[first, HR, 0, 2] == 1  # the steal belongs to the step of the home run
    assert steps[8 + 0, BB, 8 + first, 0] == 1
    assert steps[16 + first, OTHER, END, 0] == 1
    assert steps[0, HR, 0, 1] == 1


def test_too_few_seasons_are_refused(con):
    with pytest.raises(ValueError, match="more seasons"):
        run_transitions(con, 2000, 2000)


def test_moments_know_the_runs_to_come_but_not_the_pinch_hitter(con):
    data = load_innings(con, 2001, 2001)
    moments = [i for i in range(len(data["state"])) if data["batting_team"][i] == 0]
    assert [int(data["state"][i]) for i in moments] == [1, 0, 8, 9, 17, 0, 0, 8, 16]
    assert [int(data["runs"][i]) for i in moments] == [2, 0, 0, 0, 0, 1, 0, 0, 0]
    over = moments[5]  # the first inning is over: the second starts with v7, then v8
    assert data["inning_over"][over]
    assert data["hands"][over, 0].tolist() == [0, 1] and data["hands"][over, 1].tolist() == [1, 0]
    assert data["matchup"][over, MATCHUP.index("inning")] == 2
    assert data["matchup"][over, MATCHUP.index("pitcher_left")] == 1


def test_alternatives_are_the_bullpen_without_those_who_already_pitched(con):
    con.execute("insert into bullpen select 2001, game_id, 0, unnest(['fresh', 'hp', 'tired']), 4, unnest([0.9, 1, 0.4]) from game where season = 2001")
    con.execute("insert into pitcher_asof select * replace (unnest(['fresh', 'tired']) as person_id) from pitcher_asof where person_id = 'hp'")
    con.execute("insert into person values ('fresh', 'R', 'L')")
    data = load_innings(con, 2001, 2001)
    others = load_alternatives(con, data)
    assert set(others["pitcher_id"]) == {"fresh"}
    assert set(load_alternatives(con, data, least_available=0)["pitcher_id"]) == {"fresh", "tired"}
    assert others["moment"].tolist() == np.flatnonzero(data["batting_team"] == 0).tolist()
    assert others["pitcher"].shape == (len(others["moment"]), len(FEATURES)) and (others["pitcher_left"] == 1).all()


def test_a_single_game(con):
    assert set(load_innings(con, 2000, 2001, game="BOS200104010")["game_id"]) == {"BOS200104010"}


def test_rules_are_those_of_the_league_unless_turned_on_or_off(con):
    data = load_innings(con, 2001, 2001)
    assert data["three_batter_minimum"].all() and not data["automatic_runner"].any()
    data = load_innings(con, 2001, 2001, rules={"three_batter_minimum": False, "automatic_runner": True})
    assert data["automatic_runner"].all() and not data["three_batter_minimum"].any()
    with pytest.raises(ValueError, match="golden_goal"):
        load_innings(con, 2001, 2001, rules={"golden_goal": True})


def test_chain_adds_up_the_plate_appearances():
    torch = pytest.importorskip("torch")
    from baseball.model.matchup import Matchup
    from baseball.model.player2vec import Player2Vec
    from baseball.model.runs import run_distribution

    # a game with two outcomes: a home run (one run, runners stay as they are) or an out
    moves = np.zeros((STATES, len(PA_OUTCOMES) + 1, STATES + 1, MAX_RUNS + 1))
    for s in range(STATES):
        moves[s, :-1, s + 8 if s < 16 else END, 0] = 1
        moves[s, HR] = 0
        moves[s, HR, s, 1] = 1
    q = 0.25
    rates = np.full(len(PA_OUTCOMES), 1e-9, dtype="float32")
    rates[HR], rates[OTHER] = q, 1 - q
    record = np.r_[rates, 3.8, 0.1, 3.3].astype("float32")
    assert len(record) == len(FEATURES)
    innings = {
        "pitcher": np.tile(record, (2, 1)),
        "batters": np.tile(record, (2, 9, 1)),
        "hands": np.zeros((2, 9, 2), dtype="float32"),
        "league": np.tile(rates, (2, 1)),
        "matchup": np.zeros((2, len(MATCHUP)), dtype="float32"),
        "state": np.array([0, 16]),
    }
    torch.manual_seed(0)
    dist = run_distribution(Matchup(Player2Vec(), Player2Vec()).eval(), moves, innings)
    k = np.arange(5)
    assert dist[1, :5] == pytest.approx(q**k * (1 - q), abs=1e-4)  # one out to go
    assert dist[0, :5] == pytest.approx((k + 1) * (k + 2) / 2 * q**k * (1 - q) ** 3, abs=1e-4)  # three to go
    assert dist.sum(1) == pytest.approx([1, 1], abs=1e-5)


def test_later_innings_lose_whoever_is_used_now():
    pytest.importorskip("torch")
    from baseball.model.pc_score import LATER_QUALITY, later_runs

    a, b = LATER_QUALITY
    # an early exit of a good starter, of a bad one, a tired starter, the ninth with a reliever pitching
    now, later = np.array([1.0, 1.0, 1.0, 1.0]), np.array([8, 8, 2, 0])
    current = np.array([[0.4, 6.0, 0], [0.8, 6.0, 0], [0.4, 0.0, 0], [0.3, 3.0, 1]])
    moment, quality = np.repeat(range(4), 3), np.array([0.4, 0.5, 0.9])
    stay, more, worn = later_runs(now, later, current, moment, np.tile(quality, 4), np.ones(12), np.zeros(4))
    mean, sd = quality.mean(), quality.std()
    three, two, all_eight = (np.clip(mean + sd * (a + b * np.log(x)), 0.4, 0.9) for x in (3, 2, 8))
    assert stay == pytest.approx([5 * 0.4 + 3 * three, 8 * all_eight, 2 * two, 0])
    assert 5 * 0.8 + 3 * three > 8 * all_eight  # so the bad one would be replaced after the inning
    without = np.array([[0.5, 0.9], [0.4, 0.9], [0.4, 0.5]])  # whoever pitches now is not there later
    eight = np.clip(without.mean(1) + without.std(1) * (a + b * np.log(8)), 0.4, 0.9)
    assert more[:3] == pytest.approx(8 * eight - stay[0])
    assert more[3:6] == pytest.approx(8 * (eight - all_eight))  # which leaves only what the new one is missed for
    assert more[9:] == pytest.approx([0, 0, 0])
    # tomorrow: innings used today times how much better than the worst
    assert worn[:3] == pytest.approx(8 * (0.9 - eight) + 0.9 - quality - 3 * (0.9 - three))
    assert worn[9:] == pytest.approx([0.5 - 0.6, 0.4 - 0.6, 0 - 0.6])  # a change spares the good reliever in the game


def test_pc_score_prefers_the_better_pitcher(con):
    torch = pytest.importorskip("torch")
    from baseball.features import WinTable
    from baseball.model.matchup import Matchup
    from baseball.model.pc_score import pc_score
    from baseball.model.player2vec import Player2Vec

    moves = np.zeros((STATES, len(PA_OUTCOMES) + 1, STATES + 1, MAX_RUNS + 1))
    for s in range(STATES):
        moves[s, :-1, s + 8 if s < 16 else END, 0] = 1
        moves[s, HR] = 0
        moves[s, HR, s, 1] = 1
    scoring = np.tile(np.r_[0.7, 0.3, np.zeros(9)], (2, 1))
    data = load_innings(con, 2001, 2001, walk_offs=True, rules={"three_batter_minimum": False})
    data = {k: v[:3] for k, v in data.items()}
    better, worse = data["pitcher"][[1, 1]]
    better[HR] /= 5
    worse[HR] *= 5
    others = {"moment": np.array([1, 2]), "pitcher": np.stack([better, worse]), "pitcher_left": np.zeros(2),
              "usual_batters": np.array([4.0, 4.0]), "pitcher_id": np.array(["better", "worse"])}  # fmt: skip
    torch.manual_seed(0)
    out = pc_score(Matchup(Player2Vec(), Player2Vec()).eval(), moves, (WinTable(scoring, scoring),) * 2, data, others)
    assert np.isnan(out["pc_score"][0])  # nobody to compare with
    assert out["pc_score"][1] > 0 > out["pc_score"][2]
    assert out["other_runs"][1] < out["runs"][1]
    data["three_batter_minimum"] = np.ones(3, dtype=bool)
    ruled = pc_score(Matchup(Player2Vec(), Player2Vec()).eval(), moves, (WinTable(scoring, scoring),) * 2, data, others)
    assert (np.isnan(ruled["pc_score"]) >= ~ruled["allowed"]).all() and not ruled["allowed"].all()


def test_pc_score_of_a_moment_does_not_depend_on_the_others(con):
    torch = pytest.importorskip("torch")
    from baseball.features import WinTable
    from baseball.model.matchup import Matchup
    from baseball.model.pc_score import pc_score, runs_per_inning
    from baseball.model.player2vec import Player2Vec

    rng = np.random.default_rng(0)
    data = load_innings(con, 2001, 2001, walk_offs=True, rules={"three_batter_minimum": False})
    data = {k: v[:3].copy() for k, v in data.items()}
    for name in ("game_id", "batting_team", "pitcher_id", "pitcher", "league"):  # one game and pitcher
        data[name][:] = data[name][0]
    data["matchup"][:, MATCHUP.index("bats_at_home")] = 0
    batters = np.tile(data["pitcher"][0], (9, 1)) * rng.uniform(0.7, 1.3, (9, 1)).astype("float32")
    pinch = batters.copy()
    pinch[4, HR] *= 3
    data["batters"] = np.stack([batters, np.roll(batters, -3, axis=0), pinch])
    data["hands"][:] = 0
    moves = np.zeros((STATES, len(PA_OUTCOMES) + 1, STATES + 1, MAX_RUNS + 1))
    for state in range(STATES):  # a home run or an out
        moves[state, :-1, state + 8 if state < 16 else END, 0] = 1
        moves[state, HR] = 0
        moves[state, HR, state, 1] = 1
    others = {"moment": np.arange(3), "pitcher": data["pitcher"] * np.float32(0.8), "pitcher_left": np.zeros(3),
              "usual_batters": np.full(3, 4.0), "pitcher_id": np.array(["new"] * 3)}  # fmt: skip
    torch.manual_seed(0)
    model = Matchup(Player2Vec(), Player2Vec()).eval()
    ahead = runs_per_inning(model, moves, data, others["moment"], others["pitcher"], others["pitcher_left"])
    assert ahead[0] == pytest.approx(ahead[1])  # the same nine, another one due up
    assert abs(ahead[2] - ahead[0]) > 1e-4  # a pinch hitter
    tables = (WinTable(*[np.tile(np.r_[0.7, 0.3, np.zeros(9)], (2, 1))] * 2),) * 2
    together = pc_score(model, moves, tables, data, others)
    for i in range(3):
        one = {k: v[[i]] for k, v in others.items()} | {"moment": np.array([0])}
        alone = pc_score(model, moves, tables, {k: v[[i]] for k, v in data.items()}, one)
        for name in ("pc_score", "later_runs", "each_later", "each_tomorrow"):
            assert alone[name][0] == pytest.approx(together[name][i], abs=1e-6), name
