"""Lossless read/write of event files (stage S1: one game; S2+: real data)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from baseball.retro import EventFile, Record, parse_line, split_fields

FIXTURES = Path(__file__).parent / "fixtures" / "retrosheet"
GAME = FIXTURES / "BOS201904090.EVA"
ALL_FIXTURES = sorted(p for p in FIXTURES.iterdir() if p.suffix.upper().startswith(".EV"))


@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.name)
def test_every_fixture_roundtrip_is_byte_identical(path: Path):
    data = path.read_bytes()
    assert EventFile.parse(data).to_bytes() == data


def test_fixture_is_one_game_with_crlf():
    data = GAME.read_bytes()
    assert b"\r\n" in data and data.count(b"\n") == data.count(b"\r\n")
    f = EventFile.parse(data)
    assert f.preamble == ()
    assert [g.id for g in f.games] == ["BOS201904090"]


def test_fixture_record_kinds():
    kinds = {r.kind for r in EventFile.read(GAME).records}
    assert {"id", "version", "info", "start", "sub", "play"} <= kinds


@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.name)
def test_sub_is_always_preceded_by_np_play(path: Path):
    # Official description: "A sub record is always preceded by a play NP".
    # Checked on 143,564 sub records of ten seasons (1907-2024) with no exception.
    prev = None
    for r in EventFile.read(path).records:
        if r.kind == "sub":
            assert prev is not None and prev.kind == "play" and prev.fields[-1] == "NP"
        if r.kind != "com":
            prev = r


def test_quoted_comma_is_not_a_separator():
    line = 'start,abcd001,"Last, First",0,1,6'
    assert split_fields(line) == ["start", "abcd001", '"Last, First"', "0", "1", "6"]
    rec = parse_line(line)
    assert rec.kind == "start" and rec.fields[1] == '"Last, First"'
    assert rec.text() == line


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"id,AAA202001010\n",  # LF only
        b"id,AAA202001010\r\ninfo,site,AAA01",  # no final terminator
        b"\r\nid,AAA202001010\r\n\r\n",  # blank lines
        b"id,AAA202001010\r\ncom,\r\ncom\r\ncom,\"a,b\"\r\n",  # empty and bare fields
        b"id,AAA202001010\r\ncom,\"x\x85y\x0cz\"\r\n",  # bytes that splitlines() would split on
        b'id,AAA202001010\r\ncom,"unterminated\r\n',  # open quote
        bytes(range(256)).replace(b"\n", b"").replace(b"\r", b""),  # every byte value
    ],
)
def test_roundtrip_of_edge_cases(data: bytes):
    assert EventFile.parse(data).to_bytes() == data


def test_records_before_first_id_are_kept_as_preamble():
    f = EventFile.parse(b"com,\"header\"\r\nid,AAA202001010\r\nversion,2\r\n")
    assert f.preamble == (Record("com", ('"header"',), "\r\n"),)
    assert len(f.games) == 1


def test_games_split_at_each_id():
    data = b"id,AAA202001010\r\nversion,2\r\nid,AAA202001020\r\nversion,2\r\n"
    assert [g.id for g in EventFile.parse(data).games] == ["AAA202001010", "AAA202001020"]


# Stage S2+: real data outside git. Set RETROSHEET_DIR to a directory with
# extracted *.EV[ANFR] files (see docs/spec/sources-retrosheet.md).
_DATA_DIR = os.environ.get("RETROSHEET_DIR")


@pytest.mark.skipif(not _DATA_DIR, reason="RETROSHEET_DIR not set")
def test_real_files_roundtrip_is_byte_identical():
    files = sorted(p for p in Path(_DATA_DIR).iterdir() if p.suffix.upper().startswith(".EV"))
    assert files, f"no event files in {_DATA_DIR}"
    bad = [p.name for p in files if EventFile.read(p).to_bytes() != p.read_bytes()]
    assert not bad, f"round trip differs: {bad}"
