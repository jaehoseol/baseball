"""Syntax of the event field of a ``play`` record (no baseball semantics).

``basic/modifier/modifier.advance;advance`` where parentheses may nest and
contain ``/`` and ``.``  (e.g. ``S4/G34.2-H(E4/TH)(UR)(NR);1-3;B-2``).
The official description is https://www.retrosheet.org/eventfile.htm.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class EventSyntaxError(ValueError):
    pass


def split_top(text: str, sep: str, maxsplit: int = -1) -> list[str]:
    """Split on ``sep`` outside parentheses."""
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == sep and depth == 0 and (maxsplit < 0 or len(parts) < maxsplit):
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def groups_of(text: str) -> tuple[str, ...]:
    """The contents of consecutive top-level ``(...)`` groups, e.g. ``(E4/TH)(UR)``."""
    out: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                out.append(text[start:i])
            elif depth < 0:
                raise EventSyntaxError(f"unbalanced parentheses in {text!r}")
    if depth != 0:
        raise EventSyntaxError(f"unbalanced parentheses in {text!r}")
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Advance:
    """One runner movement such as ``2-H``, ``1X3(26)`` or ``B-1``."""

    start: str  # '1', '2', '3' or 'B' (batter)
    end: str  # '1', '2', '3' or 'H'
    out: bool
    params: tuple[str, ...] = ()  # contents of the parenthesized groups


_ADVANCE = re.compile(r"^([123B])([-X])([123HB])(.*)$")


def parse_advance(text: str) -> Advance:
    m = _ADVANCE.match(text)
    if not m:
        raise EventSyntaxError(f"bad advance {text!r}")
    start, sign, end, rest = m.groups()
    if rest and not rest.startswith("("):
        raise EventSyntaxError(f"bad advance parameters in {text!r}")
    return Advance(start, end, sign == "X", groups_of(rest))


@dataclass(frozen=True, slots=True)
class PlayEvent:
    raw: str
    basic: str
    modifiers: tuple[str, ...]
    advances: tuple[Advance, ...]


def parse_event(raw: str) -> PlayEvent:
    # '#', '!' and '?' only express doubt or emphasis; they carry no information
    # for state tracking (the raw text stays in `raw`).
    text = raw.replace("#", "").replace("!", "").replace("?", "")
    head, *adv = split_top(text, ".", maxsplit=1)
    parts = split_top(head, "/")
    basic = parts[0]
    # '+' and '-' after a modifier are hit-hardness marks (e.g. "G5+").
    modifiers = tuple(m.replace("+", "").replace("-", "") for m in parts[1:])
    advances = tuple(parse_advance(a) for a in split_top(adv[0], ";")) if adv and adv[0] else ()
    if not basic:
        raise EventSyntaxError(f"empty basic play in {raw!r}")
    return PlayEvent(raw, basic, modifiers, advances)
