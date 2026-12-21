"""Compare a replayed game with its Retrosheet Game Log row (the oracle)."""

from __future__ import annotations

import glob
import re
import sys
from collections import Counter

from baseball.retro.engine import Replay, replay
from baseball.retro.eventfile import EventFile
from baseball.retro.gamelog import GameLogRow, read_gamelog

# not compared: AB (needs the batter-event classification) and RBI (credit rules)
COMPARED = ("H", "2B", "3B", "HR", "SH", "SF", "HBP", "BB", "IBB", "K", "SB", "CS", "GDP", "CI", "LOB")
_LINE_TOKEN = re.compile(r"\((\d+)\)|(\d|x)")


def parse_line_score(text: str) -> dict[int, int]:
    """``'010(10)02x'`` -> runs by inning; ``x`` (not batted) is left out."""
    runs: dict[int, int] = {}
    inning = 0
    for m in _LINE_TOKEN.finditer(text):
        inning += 1
        token = m.group(2)
        if token == "x":
            continue
        runs[inning] = int(m.group(1)) if m.group(1) is not None else int(token)
    return runs


def compare(rep: Replay, row: GameLogRow) -> list[str]:
    """Return a list of differences (empty when the game agrees with the log)."""
    diffs: list[str] = []
    t = rep.totals
    score = (t.score(0), t.score(1))
    if score != row.runs:
        diffs.append(f"score {score} != {row.runs}")
    if row.outs is not None and t.outs != row.outs:
        diffs.append(f"outs {t.outs} != {row.outs}")
    for team in (0, 1):
        expected = parse_line_score(row.line[team])
        mine = {i: r for i, r in t.runs_by_inning[team].items() if r or i in expected}
        if any(mine.get(i, 0) != expected.get(i, 0) for i in set(mine) | set(expected)):
            diffs.append(f"line score team {team}: {dict(sorted(mine.items()))} != {dict(sorted(expected.items()))}")
        for key in COMPARED:
            want = row.offense[team][key]
            if want is not None and t.counts[team][key] != want:
                diffs.append(f"{key} team {team}: {t.counts[team][key]} != {want}")
    return diffs


def validate_files(event_paths, gamelog_path) -> tuple[Counter, dict[str, list[str]], int]:
    """Replay every game and compare; returns (summary, details by game id, games seen)."""
    rows = {r.game_id: r for r in read_gamelog(gamelog_path)}
    summary: Counter = Counter()
    details: dict[str, list[str]] = {}
    games = 0
    for path in event_paths:
        for game in EventFile.read(path).games:
            games += 1
            rep = replay(game)
            row = rows.get(game.id)
            if row is None:
                summary["no_gamelog_row"] += 1
                continue
            problems = [f"anomaly {a}" for a in rep.anomalies] + compare(rep, row)
            for p in problems:
                summary[p.split()[0] if not p.startswith("anomaly") else p.split(":")[0]] += 1
            if problems:
                details[game.id] = problems
    return summary, details, games


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m baseball.retro.validate EVENT_DIR GAMELOG_FILE")
        return 2
    paths = sorted(glob.glob(f"{argv[0]}/*.EV[ANFR]"))
    summary, details, games = validate_files(paths, argv[1])
    print(f"games {games}  disagreeing {len(details)}  summary {dict(summary)}")
    for gid, problems in list(details.items())[:20]:
        print(" ", gid, "; ".join(problems)[:200])
    return 1 if details else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
