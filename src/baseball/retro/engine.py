"""Game state engine: replays the records of one game.

It tracks the half-inning, outs, runners, score and the lineups, and reports
anything that does not fit (``anomalies``) instead of guessing. Semantics follow
https://www.retrosheet.org/eventfile.htm.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from baseball.retro.eventfile import Game
from baseball.retro.event import EventSyntaxError, PlayEvent, groups_of, parse_event, split_top
from baseball.retro.records import Record

BASE_ORDER = {"1": 1, "2": 2, "3": 3, "H": 4}
_STEAL_SOURCE = {"2": "1", "3": "2", "H": "3"}
_RUNNER_TOKEN = re.compile(r"^(SB|CS|POCS|PO)([123H])(.*)$")
_RUNNER_PLAIN = {"DI", "OA", "PB", "WP", "BK"}
_OUT_SEGMENT = re.compile(r"([0-9U]+)(?:\(([B123])\))?")
_OUT_SEQUENCE = re.compile(r"^(?:[0-9U]+(?:\([B123]\))?)+$")
_HIT_DEST = {"S": "1", "D": "2", "T": "3", "DGR": "2", "HR": "H", "H": "H"}


@dataclass(frozen=True, slots=True)
class State:
    """Situation *before* a play."""

    inning: int
    team: int  # batting team: 0 visitor, 1 home
    outs: int
    runners: tuple[str | None, str | None, str | None]  # player ids on 1B, 2B, 3B
    score: tuple[int, int]  # (visitor, home)
    batter: str | None
    pitcher: str | None


@dataclass(frozen=True, slots=True)
class Step:
    state: State
    record: Record
    event: PlayEvent
    outs_made: int
    runs: tuple[str, ...]  # ids of the runners who scored
    batter_completed: bool
    kind: str  # result for the batter (S D T DGR HR W HP K FC E C FLE OUT), "" for runner-only plays
    moves: tuple[tuple[str, str, str], ...]  # (player id, from B/1/2/3, to 1/2/3/H/X); staying put is left out
    counts: dict[str, int]  # what this play adds to the batting team's totals


@dataclass
class Totals:
    """Per batting team: what the oracle (game log) can be compared against."""

    runs_by_inning: tuple[dict[int, int], dict[int, int]] = field(
        default_factory=lambda: (defaultdict(int), defaultdict(int))
    )
    counts: tuple[Counter, Counter] = field(default_factory=lambda: (Counter(), Counter()))
    outs: int = 0

    def score(self, team: int) -> int:
        return sum(self.runs_by_inning[team].values())


@dataclass
class Replay:
    game_id: str
    steps: list[Step] = field(default_factory=list)
    totals: Totals = field(default_factory=Totals)
    anomalies: list[str] = field(default_factory=list)


@dataclass
class _Outcome:
    batter_event: bool = False  # the batter is involved (a plate appearance may end)
    pa_ends: bool = False
    kind: str = ""  # category of the batter result
    dest: dict[str, str] = field(default_factory=dict)  # '1','2','3','B' -> '1','2','3','H','X'
    counts: Counter = field(default_factory=Counter)


_NOT_FIELDING = {"UR", "NR", "RBI", "TUR", "NORBI", "NOUR", "TH", "PB", "WP"}


def _error_in(group_texts: tuple[str, ...]) -> bool:
    """True when an error cancels the out the groups describe.

    Every fielding group carries an error -> nobody made the out: ``(7E4)``,
    ``(E4)``, ``(8E2)(E8)``.  If one group is a clean putout the out stands
    even though an error happened elsewhere in the play: ``(E9)(95)``,
    ``(6E4)(45)``, ``(865)(E8)``.
    """
    fielding = [g for g in group_texts if g not in _NOT_FIELDING]
    return bool(fielding) and all("E" in g for g in fielding)


class Engine:
    def __init__(self) -> None:
        self.replay = Replay("")
        self.lineup = [[None] * 10, [None] * 10]  # [team][batting order 1..9]
        self.slot_pos = [[0] * 10, [0] * 10]
        self.defense: list[dict[int, str]] = [{}, {}]
        self.pointer = [1, 1]
        self.half: tuple[int, int] | None = None
        self.outs = 0
        self.runners: list[str | None] = [None, None, None]
        self.score = [0, 0]
        self.pending_runners: list[tuple[str, str]] = []
        self.real_plays = 0  # plays in this half-inning other than substitution markers
        self.team_ids: dict[str, str] = {}

    # -- helpers ---------------------------------------------------------
    def anomaly(self, kind: str, detail: str = "") -> None:
        self.replay.anomalies.append(f"{kind}: {detail}" if detail else kind)

    def state(self, team: int, inning: int) -> State:
        order = self.pointer[team]
        return State(
            inning,
            team,
            self.outs,
            (self.runners[0], self.runners[1], self.runners[2]),
            (self.score[0], self.score[1]),
            self.lineup[team][order],
            self.defense[1 - team].get(1),
        )

    # -- records ---------------------------------------------------------
    def run(self, game: Game) -> Replay:
        self.replay.game_id = game.id
        for rec in game.records:
            handler = getattr(self, f"_on_{rec.kind}", None)
            if handler:
                handler(rec)
        self._end_half()
        return self.replay

    def _on_start(self, rec: Record) -> None:
        pid, team, order, pos = rec.fields[0], int(rec.fields[2]), int(rec.fields[3]), int(rec.fields[4])
        if order > 0:
            self.lineup[team][order] = pid
            self.slot_pos[team][order] = pos
        self.defense[team][pos] = pid

    def _on_sub(self, rec: Record) -> None:
        pid, team, order, pos = rec.fields[0], int(rec.fields[2]), int(rec.fields[3]), int(rec.fields[4])
        if order > 0:
            old = self.lineup[team][order]
            self.lineup[team][order] = pid
            if pos == 12 and old in self.runners:  # pinch runner takes the base
                self.runners[self.runners.index(old)] = pid
            if pos in (11, 12):
                if self.slot_pos[team][order] == 10:  # a PH/PR for the DH becomes the DH
                    self.defense[team][10] = pid
                else:
                    self.slot_pos[team][order] = pos
            else:
                self.slot_pos[team][order] = pos
                self.defense[team][pos] = pid
        else:  # pitcher batting order 0 (DH games)
            self.defense[team][pos] = pid

    def _on_ladj(self, rec: Record) -> None:
        self.pointer[int(rec.fields[0])] = int(rec.fields[1])

    def _on_radj(self, rec: Record) -> None:
        pid, base = rec.fields[0], rec.fields[1]
        if self.half is not None and self.real_plays == 0 and base in ("1", "2", "3"):
            # the half-inning was already opened by substitution markers
            self.runners[int(base) - 1] = pid
        else:
            self.pending_runners.append((pid, base))

    def _end_half(self) -> None:
        if self.half is None:
            return
        team = self.half[1]
        self.replay.totals.counts[team]["LOB"] += sum(r is not None for r in self.runners)

    def _new_half(self, inning: int, team: int) -> None:
        if self.half is not None:
            if self.outs < 3:
                self.anomaly("short_half", f"{self.half} ended with {self.outs} outs")
            self._end_half()
        self.half = (inning, team)
        self.real_plays = 0
        self.outs = 0
        self.runners = [None, None, None]
        for pid, base in self.pending_runners:
            if base in "123":
                self.runners[int(base) - 1] = pid
        self.pending_runners = []

    def _on_play(self, rec: Record) -> None:
        inning, team, batter = int(rec.fields[0]), int(rec.fields[1]), rec.fields[2]
        raw = rec.fields[-1]
        if self.half != (inning, team):
            self._new_half(inning, team)
        expected = self.lineup[team][self.pointer[team]]
        if batter != expected:
            self.anomaly("batter_mismatch", f"{inning}/{team} {batter} != {expected}")
        before = self.state(team, inning)
        try:
            event = parse_event(raw)
            outcome = self._interpret(event)
        except (EventSyntaxError, ValueError) as exc:
            self.anomaly("unparsed_event", f"{raw!r}: {exc}")
            return
        if event.basic != "NP":
            self.real_plays += 1
        outs_made, runs, moves = self._apply(outcome, batter, team, inning, raw)
        counts = outcome.counts
        mods = set(event.modifiers)  # a modifier written twice (``/SF/SF``) counts once
        if mods & {"GDP", "BGDP"} and "SH" not in mods:  # a sacrifice that ends in a double play is no GDP
            counts["GDP"] += 1
        counts["SH"] += "SH" in mods
        counts["SF"] += "SF" in mods
        self.replay.totals.counts[team].update(counts)
        if outcome.pa_ends:
            self.pointer[team] = self.pointer[team] % 9 + 1
        self.replay.steps.append(
            Step(
                before, rec, event, outs_made, tuple(runs), outcome.pa_ends, outcome.kind, moves,
                {k: v for k, v in counts.items() if v},
            )
        )

    # -- semantics -------------------------------------------------------
    def _runner_event(self, token: str, out: _Outcome) -> None:
        name, extra = re.match(r"^([A-Z]+)(.*)$", token).groups()
        if name in _RUNNER_PLAIN or name == "NP":
            return
        m = _RUNNER_TOKEN.match(token)
        if m:
            kind, base, rest = m.groups()
            error = _error_in(groups_of(rest))
            if kind == "SB":
                src = _STEAL_SOURCE[base]
                out.dest.setdefault(src, base)
                out.counts["SB"] += 1
            elif kind in ("CS", "POCS"):
                src = _STEAL_SOURCE[base]
                out.dest.setdefault(src, base if error else "X")
                out.counts["CS"] += 1  # the game log counts a caught stealing even when an error saves the runner
            else:  # PO
                if not error:
                    out.dest.setdefault(base, "X")
            return
        if re.match(r"^E\d", token):
            return
        raise ValueError(f"unknown runner event {token!r}")

    def _interpret(self, ev: PlayEvent) -> _Outcome:
        out = _Outcome()
        head, *rest = split_top(ev.basic, "+")
        first = split_top(head, ";")[0]
        name = re.match(r"^[A-Z]*", first).group(0)
        runner_only = bool(_RUNNER_TOKEN.match(first)) or name in _RUNNER_PLAIN or name == "NP"
        if runner_only:
            for token in split_top(head, ";"):
                self._runner_event(token, out)
        else:
            out.batter_event = True
            out.pa_ends = True
            self._batter_event(head, ev, out)
        for part in rest:
            for token in split_top(part, ";"):
                self._runner_event(token, out)
        for adv in ev.advances:
            for g in adv.params:  # a steal recorded inside an advance, e.g. 3-H(SBH), 2XH(CSH(52))
                if g.startswith("SB"):
                    out.counts["SB"] += 1
                elif g.startswith("CS"):
                    out.counts["CS"] += 1
            end = adv.end
            if adv.out:
                end = adv.end if _error_in(adv.params) else "X"
            if adv.start == adv.end and out.dest.get(adv.start) == "X":
                continue  # ``PO2(165).2-2``: the advance only repeats the base the out happened at
            out.dest[adv.start] = end
        return out

    def _batter_event(self, head: str, ev: PlayEvent, out: _Outcome) -> None:
        c = out.counts
        m = re.match(r"^(S|D|T|DGR|HR|H)(\d*)$", head)
        if m:
            kind = m.group(1)
            out.kind = "HR" if kind == "H" else kind
            out.dest["B"] = _HIT_DEST[kind]
            c["H"] += 1
            c["2B"] += kind in ("D", "DGR")
            c["3B"] += kind == "T"
            c["HR"] += kind in ("HR", "H")
            return
        if head in ("W", "IW", "I"):
            out.kind = "W"
            out.dest["B"] = "1"
            c["BB"] += 1
            c["IBB"] += head in ("IW", "I")
        elif head == "HP":
            out.kind = "HP"
            out.dest["B"] = "1"
            c["HBP"] += 1
        elif re.match(r"^K\d*$", head):
            out.kind = "K"
            out.dest["B"] = "X"
            c["K"] += 1
        elif re.match(r"^FC\d*$", head) or re.match(r"^E\d$", head) or re.match(r"^\d+E\d$", head):
            out.kind = "FC" if head.startswith("FC") else "E"
            out.dest["B"] = "1"
        elif head == "C":
            out.kind = "C"
            out.dest["B"] = "1"
            c["CI"] += 1
        elif re.match(r"^FLE\d$", head):
            out.kind = "FLE"
            out.pa_ends = False  # the batter stays at the plate
        elif _OUT_SEQUENCE.match(head):
            out.kind = "OUT"
            batter_out = False
            segments = _OUT_SEGMENT.findall(head)
            for i, (_, who) in enumerate(segments):
                if who in ("1", "2", "3"):
                    out.dest[who] = "X"
                elif who == "B" or (not who and i == len(segments) - 1):
                    batter_out = True
            out.dest["B"] = "X" if batter_out else "1"  # a pure force out lets the batter reach
        else:
            raise ValueError(f"unknown batter event {head!r}")

    def _apply(self, out: _Outcome, batter: str, team: int, inning: int, raw: str):
        outs_made = 0
        runs: list[str] = []
        placed: dict[str, str] = {}
        ids: dict[str, str] = {}
        dests: dict[str, str] = {}
        for i, base in enumerate("123"):
            runner = self.runners[i]
            if runner is None:
                if base in out.dest and out.dest[base] != base:
                    self.anomaly("phantom_runner", f"{inning}/{team} {base} in {raw!r}")
                continue
            ids[base] = runner
            dests[base] = out.dest.get(base, "H" if out.kind in ("HR",) else base)
        if out.batter_event and out.pa_ends or "B" in out.dest:
            ids["B"] = batter
            dests["B"] = out.dest.get("B", "X")
        # runners who were not given a destination stay, unless they are forced
        changed = True
        while changed:
            changed = False
            occupied: dict[str, list[str]] = {}
            for src, dst in dests.items():
                if dst in ("1", "2", "3"):
                    occupied.setdefault(dst, []).append(src)
            for dst, srcs in occupied.items():
                if len(srcs) > 1:
                    stayers = [s for s in srcs if s in ("1", "2", "3") and s not in out.dest and dests[s] == s]
                    if stayers:
                        dests[stayers[0]] = str(int(dst) + 1) if dst != "3" else "H"
                        changed = True
        for src, dst in dests.items():
            pid = ids[src]
            if dst == "X":
                outs_made += 1
            elif dst == "H":
                runs.append(pid)
            else:
                if src in "123" and int(dst) < int(src):
                    self.anomaly("backward", f"{inning}/{team} {src}->{dst} in {raw!r}")
                if dst in placed:
                    self.anomaly("base_conflict", f"{inning}/{team} base {dst} in {raw!r}")
                placed[dst] = pid
        self.runners = [placed.get("1"), placed.get("2"), placed.get("3")]
        self.outs += outs_made
        if self.outs > 3:
            self.anomaly("too_many_outs", f"{inning}/{team} {self.outs} in {raw!r}")
        self.score[team] += len(runs)
        t = self.replay.totals
        t.outs += outs_made
        t.runs_by_inning[team][inning] += len(runs)
        moves = tuple((ids[src], src, dst) for src, dst in dests.items() if src != dst)
        return outs_made, runs, moves


def replay(game: Game) -> Replay:
    return Engine().run(game)
