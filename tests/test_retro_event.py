"""Syntax of the event field, using the examples of the official description."""

import pytest

from baseball.retro.event import EventSyntaxError, parse_advance, parse_event, split_top


def test_basic_and_modifiers():
    ev = parse_event("64(1)3/GDP/G6")
    assert ev.basic == "64(1)3"
    assert ev.modifiers == ("GDP", "G6")
    assert ev.advances == ()


def test_advances_with_groups():
    ev = parse_event("S4/G34.2-H(E4/TH)(UR)(NR);1-3;B-2")
    assert ev.basic == "S4"
    assert [(a.start, a.end, a.out) for a in ev.advances] == [("2", "H", False), ("1", "3", False), ("B", "2", False)]
    assert ev.advances[0].params == ("E4/TH", "UR", "NR")


def test_out_advance_with_nested_group():
    ev = parse_event("W.1X3(CS3(15))")
    adv = ev.advances[0]
    assert (adv.start, adv.end, adv.out) == ("1", "3", True)
    assert adv.params == ("CS3(15)",)


def test_runner_only_events():
    assert parse_event("SB3;SB2").basic == "SB3;SB2"
    ev = parse_event("CS2(2E4).1-3")
    assert ev.basic == "CS2(2E4)"
    assert ev.advances[0].end == "3"


def test_flags_are_dropped():
    assert parse_event("S7!").basic == "S7"
    assert parse_event("K#").basic == "K"
    assert parse_event("43?").basic == "43"


def test_split_top_ignores_parentheses():
    assert split_top("a;b(c;d);e", ";") == ["a", "b(c;d)", "e"]


def test_bad_advance():
    with pytest.raises(EventSyntaxError):
        parse_advance("garbage")
