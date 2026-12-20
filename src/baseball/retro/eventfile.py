"""Event file = sequence of records; games start at each ``id`` record."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from baseball.retro.records import ENCODING, Record, format_record, parse_line


def _split_lines(text: str) -> Iterator[tuple[str, str]]:
    """Yield ``(line, eol)``. Only ``\\n`` ends a line; ``\\r\\n`` is one terminator.

    ``str.splitlines`` is not used: it would also split on characters such as
    ``\\x85`` or ``\\x0c`` that can occur inside latin-1 decoded data.
    """
    segments = text.split("\n")
    for segment in segments[:-1]:
        if segment.endswith("\r"):
            yield segment[:-1], "\r\n"
        else:
            yield segment, "\n"
    if segments[-1] != "":  # last line without terminator
        yield segments[-1], ""


@dataclass(frozen=True, slots=True)
class Game:
    """The records of one game, starting with its ``id`` record."""

    records: tuple[Record, ...]

    @property
    def id(self) -> str:
        """The game id token, e.g. ``BOS201904090``."""
        return self.records[0].fields[0]


@dataclass(frozen=True, slots=True)
class EventFile:
    records: tuple[Record, ...]

    @classmethod
    def parse(cls, data: bytes) -> EventFile:
        text = data.decode(ENCODING)
        return cls(tuple(parse_line(line, eol) for line, eol in _split_lines(text)))

    @classmethod
    def read(cls, path: str | Path) -> EventFile:
        return cls.parse(Path(path).read_bytes())

    def to_bytes(self) -> bytes:
        return "".join(format_record(r) for r in self.records).encode(ENCODING)

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())

    @property
    def preamble(self) -> tuple[Record, ...]:
        """Records before the first ``id`` record (normally none)."""
        for i, r in enumerate(self.records):
            if r.kind == "id":
                return self.records[:i]
        return self.records

    @property
    def games(self) -> tuple[Game, ...]:
        games: list[Game] = []
        current: list[Record] = []
        for r in self.records:
            if r.kind == "id":
                if current:
                    games.append(Game(tuple(current)))
                current = [r]
            elif current:
                current.append(r)
        if current:
            games.append(Game(tuple(current)))
        return tuple(games)
