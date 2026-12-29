"""A situation entered by hand has to give what the batch calculation gives for the same moment (ADR 0039)."""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("torch")

from test_runs import con  # noqa: E402, F401 - a fixture

from baseball.features import END, MAX_RUNS, PA_OUTCOMES, STATES, create_snapshot, load_alternatives, load_innings  # noqa: E402
from baseball.model.matchup import Matchup  # noqa: E402
from baseball.model.player2vec import Player2Vec  # noqa: E402
from baseball.predict.__main__ import show  # noqa: E402
from baseball.predict.score import model_inputs, score  # noqa: E402
from baseball.predict.situation import Situation, read_situation  # noqa: E402
from baseball.predict.snapshot import Snapshot  # noqa: E402

DAY = dt.date(2001, 4, 1)
EXAMPLE = Path(__file__).parent.parent / "docs/templates/situation/example.toml"


@pytest.fixture
def batch(con):  # noqa: F811
    data = load_innings(con, 2001, 2001, walk_offs=True)
    return data, load_alternatives(con, data)


@pytest.fixture
def snapshot(batch, con):  # noqa: F811
    con.execute("alter table person add column usename text")
    con.execute("alter table person add column lastname text")
    con.execute("update person set usename = 'José', lastname = 'Vé-' || id")
    con.execute("insert into person values ('new', 'L', 'L', 'New', 'Man'), ('twin1', 'R', 'R', 'Same', 'Name'), ('twin2', 'L', 'R', 'Same', 'Name')")
    data = create_snapshot(con, DAY)
    moves = np.zeros((STATES, len(PA_OUTCOMES) + 1, STATES + 1, MAX_RUNS + 1))
    for s in range(STATES):
        moves[s, :-1, s + 8 if s < 16 else END, 0] = 1
        hr = PA_OUTCOMES.index("hr")
        moves[s, hr] = 0
        moves[s, hr, s, 1] = 1
    runs = np.tile(np.r_[0.7, 0.3, np.zeros(9)], (2, 1))
    return Snapshot(data | {"transitions": moves, "runs": runs, "runs_with_runner": runs, "build": np.array("x")})


SITUATION = Situation(
    date=DAY, visitor="NYA", home="BOS", inning=1, half="top", score_visitor=0, score_home=0,
    lineup=tuple(f"v{i}" for i in range(1, 10)), slot=2, pitcher="hp", pitcher_started=True, pitcher_batters_faced=1,
    pitcher_runs_allowed=0, runners=(1,),
)  # fmt: skip


def test_the_same_inputs_as_in_the_batch(batch, snapshot):
    data, others = batch
    first = {name: values[0] for name, values in data.items()}
    assert first["pitcher_id"] == "hp" and first["state"] == 1
    mine, theirs, about = model_inputs(SITUATION, snapshot)
    for name in mine:
        assert np.asarray(mine[name][0], float) == pytest.approx(np.asarray(first[name], float), rel=1e-6, nan_ok=True), name
    assert set(mine) == set(data) - {"id", "season", "game_id", "event_seq", "pitcher_id", "batting_team", "runs"}
    assert not (others["moment"] == 0).any() and not about["alternatives"]
    assert about["rules"] == ["three_batter_minimum"]


def test_score_adds_up_and_puts_the_best_first(snapshot):
    model = Matchup(Player2Vec(), Player2Vec()).eval()
    s = replace(SITUATION, available=("vp", "?L"), rules={"three_batter_minimum": False})
    r = score(s, snapshot, model, 2000)
    totals = [a["total"] for a in r["alternatives"]]
    assert len(totals) == 2 and totals == sorted(totals, reverse=True) and r["pc_score"] == pytest.approx(totals[0])
    for a in r["alternatives"]:
        assert a["now"] + a["later"] + a["next_days"] == pytest.approx(a["total"], abs=1e-6)
    assert "?L" in r["warnings"][0] and r["manager"] is None
    assert "PC Score" in show(s, r)

    ruled = score(replace(s, rules=None), snapshot, model, 2000)
    assert not ruled["allowed"] and ruled["pc_score"] is None and "바꿀 수 없습니다" in show(s, ruled)
    start = replace(s, rules=None, moment="inning_start", runners=(), inning=2)
    assert score(start, snapshot, model, 2000)["allowed"]  # he has finished an inning
    nobody = score(SITUATION, snapshot, model, 2001)
    assert nobody["alternatives"] == [] and nobody["pc_score"] is None and len(nobody["warnings"]) == 4
    assert show(SITUATION, nobody)
    snapshot.data["newest_game"] = np.array("2000-04-01")  # a game that is still to come
    assert len(score(SITUATION, snapshot, model, 2001)["warnings"]) == 3


def test_players_are_found_by_name_and_never_guessed(snapshot):
    assert snapshot.ids[snapshot.find("jose ve v7")] == "v7"
    assert snapshot.ids[snapshot.find("New Man")] == "new"  # a debut
    with pytest.raises(ValueError, match="twin1.*twin2"):
        snapshot.find("Same Name")
    with pytest.raises(ValueError, match="New Man"):
        snapshot.find("New Mann")
    with pytest.raises(ValueError, match="BOS"):
        snapshot.team_league("XXX")


@pytest.mark.parametrize(
    "wrong",
    [
        {"outs": 3}, {"runners": (4,)}, {"lineup": ("v1",)}, {"slot": 0}, {"half": "middle"}, {"pitcher_started": 1},
        {"rules": {"golden_goal": True}}, {"moment": "inning_start", "outs": 1}, {"home": "NYA"},
        {"inning": 9, "half": "bottom", "score_home": 1},
    ],
)  # fmt: skip
def test_impossible_situations_are_refused(wrong):
    with pytest.raises(ValueError):
        replace(SITUATION, **wrong)


def test_the_example_can_be_read(tmp_path):
    s = read_situation(EXAMPLE)
    assert (s.fielding, s.lead, s.slot) == ("WAS", 1, 1)
    text = EXAMPLE.read_text(encoding="utf-8")
    (tmp_path / "a.toml").write_text(text.replace("slot = 1", "slto = 1"), encoding="utf-8")
    with pytest.raises(ValueError, match="slto"):
        read_situation(tmp_path / "a.toml")
    (tmp_path / "b.toml").write_text(text.replace("slot = 1", ""), encoding="utf-8")
    with pytest.raises(ValueError, match="slot"):
        read_situation(tmp_path / "b.toml")
