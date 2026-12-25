import duckdb
import numpy as np
import pytest
import torch

from baseball.features import MANAGER, create_manager_inputs, load_manager_inputs
from baseball.learn.manager import fit, load_manager_model, predict, save
from baseball.retro import EventFile
from baseball.warehouse.extract import extract
from baseball.warehouse.schema import SEASON_TABLES


def game(day, *, visitor_pitcher="vp", change=True):
    lines = [f"id,BOS2000040{day}0", "version,2", "info,visteam,NYA", "info,hometeam,BOS", f"info,date,2000/04/0{day}"]
    lines += ["info,number,0", "info,usedh,true"]
    for team, prefix, pitcher in ((0, "v", visitor_pitcher), (1, "h", "hp")):
        lines += [f'start,{prefix}{i},"{prefix}{i}",{team},{i},{i + 1}' for i in range(1, 9)]
        lines += [f'start,{prefix}9,"{prefix}9",{team},9,10', f'start,{pitcher},"{pitcher}",{team},0,1']
    lines += [f"play,1,0,v{i},00,X,S8" for i in (1, 2)]
    if change:
        lines.append('sub,relief,"R",1,0,1')
    lines += [f"play,1,0,v{i},00,X,8" for i in (3, 4, 5)]
    lines += [f"play,1,1,h{i},00,X,8" for i in (1, 2, 3)]
    lines += [f"play,2,0,v{i},00,X,8" for i in (6, 7, 8)]
    return EventFile.parse(("\r\n".join(lines) + "\r\n").encode()).games[0]


@pytest.fixture
def con():
    con = duckdb.connect()
    for name in ("game", "event", "lineup"):
        empty = SEASON_TABLES[name].empty_table()  # noqa: F841 - read by duckdb
        con.execute(f"create table {name} as select *, 2000 as season from empty")
    for g in (game(1), game(4, visitor_pitcher="relief", change=False)):
        tables = extract(g, "2000BOS.EVA", "AL")
        for name in ("game", "event", "lineup"):
            marks = ", ".join("?" * len(SEASON_TABLES[name]))
            con.executemany(f"insert into {name} values ({marks}, 2000)", tables[name])
    con.execute("create table person as select * from (values ('hp', 'R', 'L'), ('v3', 'B', 'R')) t(id, bats, throws)")
    create_manager_inputs(con)
    return con


def test_usage_comes_from_earlier_games_only(con):
    data = load_manager_inputs(con, 2000, 2000)
    row = {
        (g[-2], int(t), int(e)): dict(zip(MANAGER, x))
        for g, t, e, x in zip(data["game_id"], data["batting_team"], data["event_seq"], data["x"])
    }
    first = [v for (day, team, _), v in row.items() if day == "1" and team == 0]
    second = [v for (day, team, _), v in row.items() if day == "4" and team == 0]
    assert all(np.isnan(v["usual_batters"]) and np.isnan(v["rest"]) for v in first)
    # hp faced two batters on the first, as the starter
    assert (second[0]["usual_batters"], second[0]["started"], second[0]["rest"]) == (2, 1, 3)
    visitors = [v for (day, team, _), v in row.items() if day == "4" and team == 1]
    assert (visitors[0]["usual_batters"], visitors[0]["started"], visitors[0]["rest"]) == (6, 0, 3)
    assert np.isnan(first[0]["change_rate"])  # no season before
    assert (first[1]["throws_left"], first[1]["bats_both"], first[1]["bats_left"]) == (1, 1, 0)


def test_sides_are_consecutive_and_the_label_marks_the_change(con):
    data = load_manager_inputs(con, 2000, 2000)
    assert data["side"].tolist() == sorted(data["side"]) and data["side"][-1] == 3
    day_one = (np.char.endswith(data["game_id"].astype(str), "10")) & (data["batting_team"] == 0)
    label = data["replaced"][day_one]
    assert label[:-1].tolist() == [0, 1, 0, 0, 0, 0, 0]
    assert np.isnan(label[-1])
    assert set(load_manager_inputs(con, 2000, 2000, game="BOS200004040")["side"]) == {0, 1}


def test_model_uses_the_past_only_and_survives_saving(tmp_path):
    rng = np.random.default_rng(0)
    side = np.repeat(np.arange(600), rng.integers(3, 12, 600))
    x = rng.normal(size=(len(side), len(MANAGER))).astype("float32")
    x[rng.random(x.shape) < 0.1] = np.nan
    y = (np.nan_to_num(x[:, 0]) > 0.5).astype("float32")
    y[rng.random(len(y)) < 0.05] = np.nan
    data = {"side": side, "x": x, "replaced": y}
    model = fit(data, epochs=6, batch=32)
    p, known = predict(model, data), ~np.isnan(y)
    assert ((p[known] > 0.5) == (y[known] == 1)).mean() > 0.9
    # cutting every side short does not change what was said before
    place = np.arange(len(side)) - np.searchsorted(side, side)
    early = place < 3
    cut = predict(model, {"side": side[early], "x": x[early]})
    assert cut == pytest.approx(p[early], abs=1e-5)
    save(model, tmp_path / "manager", last_season=2015)
    assert predict(load_manager_model(tmp_path / "manager"), data) == pytest.approx(p)
    assert not torch.isnan(model.center).any()
