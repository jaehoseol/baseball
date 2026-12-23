"""ADR 0012: does a different pitcher complete the next plate appearance?"""

import duckdb
import pytest

from baseball.features import create_pitching_change_label
from baseball.retro import EventFile
from baseball.warehouse.extract import extract


def labels(*events):
    """events: (batting_team, pitcher, is_pa); returns {event_seq: replaced}"""
    con = duckdb.connect()
    con.execute(
        "create table event (season int, game_id text, event_seq int, batting_team int, pitcher_id text, is_pa bool)"
    )
    con.executemany("insert into event values (2000, 'G', ?, ?, ?, ?)", [(i, *e) for i, e in enumerate(events)])
    create_pitching_change_label(con)
    return dict(con.execute("select event_seq, replaced from pitching_change_label").fetchall())


def test_same_pitcher_and_change_between_plate_appearances():
    assert labels((0, "a", True), (0, "a", True), (0, "b", True)) == {0: False, 1: True, 2: None}


def test_change_between_innings_ignores_the_other_team():
    assert labels((0, "a", True), (1, "x", True), (0, "b", True)) == {0: True, 1: None, 2: None}


def test_change_during_the_next_plate_appearance_counts():
    # a starts the second plate appearance (a steal happens), b completes it
    assert labels((0, "a", True), (0, "a", False), (0, "b", True)) == {0: True, 2: None}


def test_several_pitchers_in_one_plate_appearance_are_one_change():
    assert labels((0, "a", True), (0, "b", False), (0, "c", True), (0, "c", True)) == {0: True, 2: False, 3: None}


GAME = """id,BOS200004010
version,2
info,visteam,NYA
info,hometeam,BOS
{starters}
play,1,0,v1,00,X,8
play,1,0,v2,20,BB,NP
sub,relief,"R",1,0,1
play,1,0,v2,20,BB.X,8
play,1,0,v3,??,,NP
sub,third,"T",1,0,1
play,1,0,v3,??,,8
"""


@pytest.fixture
def changes():
    lines = []
    for team, prefix in ((0, "v"), (1, "h")):
        lines += [f'start,{prefix}{i},"{prefix}{i}",{team},{i},{i + 1}' for i in range(1, 10)]
        lines.append(f'start,{prefix}p,"{prefix}p",{team},0,1')
    data = GAME.format(starters="\n".join(lines)).replace("\n", "\r\n").encode()
    return extract(EventFile.parse(data).games[0], "2000BOS.EVA", "AL")["pitching_change"]


def test_pitching_change_records_the_count_when_known(changes):
    assert [c[1:] for c in changes] == [(1, 1, "hp", "relief", 2, 0), (2, 1, "relief", "third", None, None)]
