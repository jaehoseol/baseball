"""Records of a Retrosheet event file, kept losslessly.

A record is the text of one line split into comma separated *raw* tokens.
Quotes are kept as part of the token, so ``",".join(tokens)`` gives the line
back byte for byte. Interpreting tokens (player ids, play events, ...) is
the job of later layers, not of this module.
"""

from __future__ import annotations

from dataclasses import dataclass

# Files are described as ASCII, but latin-1 maps every byte to exactly one
# character, so decoding never fails and re-encoding is exact.
ENCODING = "latin-1"


@dataclass(frozen=True, slots=True)
class Record:
    """One line: ``kind`` is the first token, ``fields`` the remaining raw tokens.

    ``eol`` is the line terminator that followed the line in the source
    (``"\\r\\n"`` in Retrosheet files, ``""`` for an unterminated last line).
    """

    kind: str
    fields: tuple[str, ...] = ()
    eol: str = "\r\n"

    def text(self) -> str:
        """The line without its terminator."""
        return ",".join((self.kind, *self.fields))


def split_fields(line: str) -> list[str]:
    """Split on commas that are outside double quotes. Quotes are kept."""
    tokens: list[str] = []
    start = 0
    in_quotes = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == "," and not in_quotes:
            tokens.append(line[start:i])
            start = i + 1
    tokens.append(line[start:])
    return tokens


def parse_line(line: str, eol: str = "\r\n") -> Record:
    tokens = split_fields(line)
    return Record(kind=tokens[0], fields=tuple(tokens[1:]), eol=eol)


def format_record(record: Record) -> str:
    return record.text() + record.eol
