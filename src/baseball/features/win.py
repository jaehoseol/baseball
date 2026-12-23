"""How likely the home team is to win between two half-innings, for average teams (ADR 0024).

Not counted per score, which is too rare for most scores, but worked out from how many runs home and visiting
teams score in an inning.
"""

from __future__ import annotations

import duckdb
import numpy as np

TOP_RUNS = 10
LEAD = 25  # leads are kept between -LEAD and LEAD
AUTOMATIC_RUNNER = 2020  # since this season extra innings start with a runner on second

_RUNS = f"""
with later as (
  select batting_team, outs, runner_1b, runner_2b, runner_3b,
    row_number() over half as nth, sum(runs) over (half rows between current row and unbounded following) as runs
  from event where season between ? and ? and inning <= 8
  window half as (partition by season, game_id, inning, batting_team order by event_seq)
)
select batting_team, least(runs, {TOP_RUNS}) as runs, count(*) filter (nth = 1),
  count(*) filter (outs = 0 and runner_1b is null and runner_2b is not null and runner_3b is null)
from later group by all
"""


def win_tables(con: duckdb.DuckDBPyConnection, first_season: int, last_season: int) -> tuple[WinTable, WinTable]:
    """The tables for games before and since AUTOMATIC_RUNNER, from the scoring in these seasons.

    Extra innings with a runner on second are taken from innings that got to a runner on second and nobody out,
    so they can be worked out from seasons without that rule too.
    """
    usual, runner = np.zeros((2, 2, TOP_RUNS + 1))
    for team, runs, started, second in con.execute(_RUNS, [first_season, last_season]).fetchall():
        usual[team, runs], runner[team, runs] = started, second
    usual, runner = (x / x.sum(axis=1, keepdims=True) for x in (usual, runner))
    return WinTable(usual, usual), WinTable(usual, runner)


class WinTable:
    """P(home team wins) at the start of a half-inning: ``at(inning, side, lead)``, side 0 top and 1 bottom."""

    def __init__(self, ordinary: np.ndarray, extra: np.ndarray, innings: int = 9):
        self.ordinary, self.extra, self.innings = ordinary, extra, innings
        lead = np.arange(-LEAD, LEAD + 1)
        final = np.where(lead > 0, 1.0, 0.0)
        # one extra inning from a tie, starting at the top: the home team wins, loses, or it is a tie again
        home_minus_visitor = np.subtract.outer(np.arange(TOP_RUNS + 1), np.arange(TOP_RUNS + 1))
        both = np.outer(extra[1], extra[0])
        win, loss = both[home_minus_visitor > 0].sum(), both[home_minus_visitor < 0].sum()
        self.tie = win / (win + loss)
        after = np.where(lead == 0, self.tie, final)  # the end of the last inning
        bottom = self._bat(extra[1], after, 1)
        bottom[lead > 0] = 1
        top = np.full(len(lead), np.nan)
        top[LEAD] = self.tie
        self._extra = np.stack([np.where(np.isnan(top), final, top), bottom])
        table = np.empty((innings + 1, 2, len(lead)))
        table[innings, 0] = after
        for i in range(innings - 1, -1, -1):
            table[i, 1] = self._bat(ordinary[1], table[i + 1, 0], 1)
            if i == innings - 1:
                table[i, 1][lead > 0] = 1  # nothing left to play
            table[i, 0] = self._bat(ordinary[0], table[i, 1], -1)
        self._table = table

    @staticmethod
    def _bat(runs: np.ndarray, after: np.ndarray, sign: int) -> np.ndarray:
        lead = np.arange(len(after))
        return sum(p * after[np.clip(lead + sign * r, 0, len(after) - 1)] for r, p in enumerate(runs))

    def at(self, inning, side, lead) -> np.ndarray:
        inning, side = np.asarray(inning, dtype=int), np.asarray(side, dtype=int)
        column = np.clip(np.asarray(lead, dtype=int), -LEAD, LEAD) + LEAD
        usual = self._table[np.minimum(inning, self.innings) - 1, side, column]
        return np.where(inning > self.innings, self._extra[side, column], usual)

    def fielding_team_wins(self, inning, batting_team, lead, inning_over) -> np.ndarray:
        """n x TOP_RUNS + 1: P(the fielding team wins) if it allows 0, 1, ... runs in the rest of ``inning``.

        ``lead`` is the fielding team's. With ``inning_over`` it bats before it is in the field again, and
        ``lead`` is from before that (see ``load_innings``).
        """
        inning, batting_team, over = (np.asarray(x).astype(int) for x in (inning, batting_team, inning_over))
        sign = np.where(batting_team == 0, 1, -1)  # the visitors bat: the fielding team is at home
        home_lead = np.asarray(lead).astype(int) * sign
        next_inning, next_side = inning + batting_team, 1 - batting_team

        def allowed(home_lead):
            home = np.column_stack([self.at(next_inning, next_side, home_lead - sign * r) for r in range(TOP_RUNS + 1)])
            return np.where(sign[:, None] > 0, home, 1 - home)

        # its own turn at bat, just before this half-inning
        own_inning, own_side = inning - (1 - batting_team), 1 - batting_team
        own_runs = np.where((own_inning > self.innings)[:, None], self.extra[own_side], self.ordinary[own_side])
        later = np.zeros((len(inning), TOP_RUNS + 1))
        for scored in range(TOP_RUNS + 1):
            lead_then = home_lead + sign * scored
            value = allowed(lead_then)
            # the game can end before the fielding team is back: after the ninth if it is not a tie, or before the
            # bottom of the ninth if the home team leads
            visitors_done = (batting_team == 0) & (own_inning >= self.innings) & (lead_then != 0)
            home_done = (batting_team == 1) & (own_inning >= self.innings) & (lead_then > 0)
            value[visitors_done] = (lead_then[visitors_done] > 0)[:, None]
            value[home_done] = 0
            later += own_runs[:, scored, None] * value
        return np.where(over[:, None] == 1, later, allowed(home_lead))
