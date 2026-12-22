"""Turns one game into rows of the warehouse tables."""

from __future__ import annotations

import datetime as dt

from baseball.retro import Game, replay

Rows = dict[str, list[tuple]]

# the event file extension names the league; an unknown one must fail, not be guessed
LEAGUES = {".EVA": "AL", ".EVN": "NL", ".EVF": "FL", ".EVR": "NGL"}


def _info(game: Game) -> dict[str, str]:
    return {r.fields[0]: r.fields[1] for r in game.records if r.kind == "info" and len(r.fields) > 1}


def _count(text: str) -> tuple[int | None, int | None]:
    if len(text) == 2 and text.isdigit():
        return int(text[0]), int(text[1])
    return None, None


def extract(game: Game, source_file: str) -> Rows:
    rep = replay(game)
    info = _info(game)
    gid = game.id
    rows: Rows = {
        "event": [], "runner_move": [], "lineup": [], "pitching_change": [],
        "anomaly": [(gid, *_split_anomaly(a)) for a in rep.anomalies],
    }  # fmt: skip

    steps = [s for s in rep.steps if s.event.basic != "NP"]
    for seq, s in enumerate(steps):
        st, c = s.state, s.counts
        _, _, batter, count, pitches, text = s.record.fields
        rows["event"].append(
            (
                gid, seq, st.inning, st.team, st.outs, *st.runners, *st.score, batter, st.pitcher,
                *_count(count), pitches or None, text, s.kind or None, s.batter_completed, s.outs_made,
                len(s.runs), "IBB" in c, "SH" in c, "SF" in c, "GDP" in c, c.get("SB", 0), c.get("CS", 0),
            )
        )  # fmt: skip
        rows["runner_move"].extend((gid, seq, *move) for move in s.moves)

    # substitutions take effect at the next real event
    seq = entry = 0
    pitcher: list[str | None] = [None, None]
    marker_count = ""  # count on the NP record that marks the current substitution point
    parsed = {id(s.record) for s in steps}
    for r in game.records:
        if r.kind == "play" and id(r) in parsed:
            seq += 1
            marker_count = ""
        elif r.kind == "play":
            marker_count = r.fields[3]
        elif r.kind in ("start", "sub"):
            pid, team, order, pos = r.fields[0], int(r.fields[2]), int(r.fields[3]), int(r.fields[4])
            rows["lineup"].append((gid, entry, seq, r.kind == "start", team, order, pos, pid))
            entry += 1
            if pos == 1:
                if r.kind == "sub" and pitcher[team] != pid:
                    rows["pitching_change"].append((gid, seq, team, pitcher[team], pid, *_count(marker_count)))
                pitcher[team] = pid

    rows["game"] = [
        (
            gid, LEAGUES[source_file[-4:].upper()], dt.date(int(gid[3:7]), int(gid[7:9]), int(gid[9:11])), int(gid[11]),
            info.get("visteam"), info.get("hometeam"), info.get("site"),
            info.get("usedh", "").lower() == "true", info.get("htbf", "").lower() == "true",
            rep.totals.score(0), rep.totals.score(1), len(steps), info.get("pitches"), source_file,
        )
    ]  # fmt: skip
    return rows


def _split_anomaly(text: str) -> tuple[str, str]:
    kind, _, detail = text.partition(": ")
    return kind, detail
