"""What PC Score may know when a plate appearance ends."""

import duckdb
import pytest

from baseball.features import create_pitching_situation
from baseball.retro import EventFile
from baseball.warehouse.extract import extract
from baseball.warehouse.schema import SEASON_TABLES

GAME = """id,BOS200004010
version,2
info,visteam,NYA
info,hometeam,BOS
info,date,2000/04/01
info,number,0
info,usedh,true
{starters}
play,1,0,v1,00,X,S8
play,1,0,v2,12,CBSX,HR/9.1-H
play,1,0,v3,00,X,8
play,1,0,v4,00,X,8
play,1,0,v5,00,X,8
play,1,1,h1,00,X,HR/9
play,1,1,h2,00,X,8
play,1,1,h3,00,X,8
play,1,1,h4,00,X,8
play,2,0,v6,??,,NP
sub,relief,"R",1,0,1
play,2,0,v6,??,,NP
sub,pinch,"P",0,6,11
play,2,0,pinch,??,,W
play,2,0,v7,00,X,8
"""


@pytest.fixture
def rows():
    lines = []
    for team, prefix in ((0, "v"), (1, "h")):
        lines += [f'start,{prefix}{i},"{prefix}{i}",{team},{i},{i + 1}' for i in range(1, 9)]
        lines += [f'start,{prefix}9,"{prefix}9",{team},9,10', f'start,{prefix}p,"{prefix}p",{team},0,1']
    data = GAME.format(starters="\n".join(lines)).replace("\n", "\r\n").encode()
    tables = extract(EventFile.parse(data).games[0], "2000BOS.EVA", "AL")
    con = duckdb.connect()
    for name in ("game", "event", "lineup"):
        schema = SEASON_TABLES[name]
        empty = schema.empty_table()  # noqa: F841 - read by duckdb
        con.execute(f"create table {name} as select *, 2000 as season from empty")
        con.executemany(f"insert into {name} values ({', '.join('?' * len(schema))}, 2000)", tables[name])
    create_pitching_situation(con)
    out = con.execute("select * from pitching_situation order by event_seq").to_arrow_table().to_pylist()
    return {(r["pitcher_id"], r["batters_faced"]): r for r in out}


def test_runs_and_runners_are_those_after_the_plate_appearance(rows):
    single, homer = rows["hp", 1], rows["hp", 2]
    assert (single["on_1b"], single["lead"], single["outs"], single["runs_allowed"]) == (True, 0, 0, 0)
    assert (homer["on_1b"], homer["lead"], homer["runs_allowed"], homer["reached"]) == (False, -2, 2, 2)
    assert (single["pitches"], homer["pitches"]) == (1, 5)


def test_what_happens_before_the_pitcher_returns_is_not_known_yet(rows):
    last = rows["hp", 5]
    # the home run of his own team and the pinch hitter for v6 both come later
    assert (last["inning"], last["inning_over"], last["outs"], last["lead"]) == (1, True, 3, -2)
    assert last["next_batter_id"] == "v6"


def test_a_reliever_starts_from_zero_and_pitches_can_be_unknown(rows):
    walk = rows["relief", 1]
    assert (walk["is_starter"], walk["pitches"], walk["on_1b"], walk["next_batter_id"]) == (False, None, True, "v7")
    assert rows["hp", 1]["is_starter"]
