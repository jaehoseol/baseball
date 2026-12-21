"""Rare features across eras, one real game each (see fixtures/retrosheet/NOTICE.txt).

These pin down facts of the official description that later layers rely on.
"""

from __future__ import annotations

from pathlib import Path

from baseball.retro import EventFile

FIXTURES = Path(__file__).parent / "fixtures" / "retrosheet"


def game(name: str):
    (g,) = EventFile.read(FIXTURES / name).games
    return g


def of_kind(g, kind):
    return [r for r in g.records if r.kind == kind]


def info(g) -> dict[str, str]:
    return {r.fields[0]: r.fields[1] if len(r.fields) > 1 else "" for r in of_kind(g, "info")}


def test_each_fixture_is_exactly_one_game_named_by_its_id():
    for path in sorted(FIXTURES.iterdir()):
        if path.suffix.upper().startswith(".EV"):
            (g,) = EventFile.read(path).games
            assert g.id == path.stem


def test_federal_league_uses_evf_and_has_ladj_batting_out_of_turn():
    g = game("BRF191406020.EVF")
    assert [r.text() for r in of_kind(g, "ladj")][0] == "ladj,0,9"  # team 0 bats 9th spot next


def test_badj_and_presadj_in_1907():
    assert of_kind(game("BOS190706070.EVA"), "badj")
    assert of_kind(game("BOS190706270.EVA"), "presadj")


def test_home_team_bats_first_reverses_the_order_of_teams():
    g = game("CIN190706092.EVN")
    assert info(g)["htbf"] == "true"
    assert of_kind(g, "start")[0].fields[2] == "1"  # home team's starters come first
    assert of_kind(g, "play")[0].fields[1] == "1"  # and it bats first


def test_padj_is_pitcher_id_and_hand():
    # Greg Harris pitched left-handed in 1995.
    assert [r.text() for r in of_kind(game("MON199509280.EVN"), "padj")][0] == "padj,harrg001,L"


def test_radj_places_the_extra_inning_runner_in_2020():
    g = game("ANA202008010.EVA")
    runners = of_kind(g, "radj")
    assert runners and all(r.fields[1] == "2" for r in runners)


def test_starting_pitcher_can_also_be_the_dh_since_2022():
    g = game("ANA202204070.EVA")
    ohtani = [r for r in of_kind(g, "start") if r.fields[0] == "ohtas001"]
    positions = sorted(r.fields[4] for r in ohtani)
    assert positions == ["1", "10"]  # pitcher and DH, listed twice
    pitcher = next(r for r in ohtani if r.fields[4] == "1")
    assert pitcher.fields[3] == "0"  # the pitcher's batting order is 0 when the DH is used
