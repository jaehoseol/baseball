"""Reader for Retrosheet Game Logs (used as the oracle for the state engine).

Field numbers follow https://www.retrosheet.org/gamelogs/glfields.txt (1-indexed).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass

_OFFENSE = ("AB", "H", "2B", "3B", "HR", "RBI", "SH", "SF", "HBP", "BB", "IBB", "K", "SB", "CS", "GDP", "CI", "LOB")


@dataclass(frozen=True, slots=True)
class GameLogRow:
    date: str
    number: str
    visitor: str
    home: str
    runs: tuple[int, int]
    outs: int | None
    line: tuple[str, str]
    offense: tuple[dict[str, int | None], dict[str, int | None]]
    extra: str

    @property
    def game_id(self) -> str:
        return f"{self.home}{self.date}{self.number}"


def _int(text: str) -> int | None:
    return int(text) if text.strip() else None


def _offense(row: list[str], first: int) -> dict[str, int | None]:
    """Counting stats; ``None`` where the log has no value (it uses -1 for unknown)."""
    out: dict[str, int | None] = {}
    for i, k in enumerate(_OFFENSE):
        v = _int(row[first - 1 + i])
        out[k] = None if v is None or v < 0 else v
    return out


def parse_row(row: list[str]) -> GameLogRow:
    return GameLogRow(
        date=row[0],
        number=row[1],
        visitor=row[3],
        home=row[6],
        runs=(int(row[9]), int(row[10])),
        outs=_int(row[11]),
        line=(row[19], row[20]),
        offense=(_offense(row, 22), _offense(row, 50)),
        extra=row[159] if len(row) > 159 else "",
    )


def read_gamelog(path) -> list[GameLogRow]:
    with open(path, encoding="latin-1", newline="") as fh:
        return [parse_row(r) for r in csv.reader(fh) if r]
