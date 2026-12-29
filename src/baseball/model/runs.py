"""Runs in the rest of a half-inning if this pitcher stays in (ADR 0022).

No training of its own: the matchup model says how each plate appearance may end, counted transitions say what
that does to runners and outs, and the two are chained through the lineup until three are out.
"""

from __future__ import annotations

import numpy as np
import torch

from baseball.features import END, MATCHUP, MAX_RUNS, STATES
from baseball.model.matchup import Matchup, formula

TOP = 10  # "10 runs or more"
BATTERS = 18  # after two rounds through the lineup an inning counts as over
_BY_STATE = [MATCHUP.index(x) for x in ("outs", "on_1b", "on_2b", "on_3b")]
_STATES = torch.tensor([[s // 8, s & 1, s >> 1 & 1, s >> 2 & 1] for s in range(STATES)], dtype=torch.float32)


def run_distribution(
    model: Matchup, transitions: np.ndarray, innings: dict[str, np.ndarray], part: int = 2000
) -> np.ndarray:
    """Probabilities of 0, 1, ... TOP runs (n x TOP + 1) for the arrays of ``load_innings``.

    The score and the runs already allowed stay as they are at the start; everything else moves on.
    """
    steps = torch.tensor(transitions, dtype=torch.float32)
    names = ("pitcher", "batters", "hands", "league", "matchup", "state")
    x = [torch.from_numpy(np.asarray(innings[k])) for k in names]
    if not len(x[0]):
        return np.zeros((0, TOP + 1), dtype="float32")
    with torch.no_grad():
        return torch.cat([_chain(model, steps, *(a[i : i + part] for a in x)) for i in range(0, len(x[0]), part)]).numpy()


def replace_pitcher(innings: dict[str, np.ndarray], moment: np.ndarray, pitcher, pitcher_left) -> dict[str, np.ndarray]:
    """The moments with a fresh pitcher in place of the current one: the input of ``run_distribution`` for him."""
    out = {k: innings[k][moment] for k in ("batters", "hands", "league", "matchup", "state")}
    out["matchup"][:, MATCHUP.index("pitcher_left")] = pitcher_left
    out["matchup"][:, [MATCHUP.index("batters_faced"), MATCHUP.index("runs_allowed")]] = 0
    return out | {"pitcher": pitcher}


def _chain(model: Matchup, steps, pitcher, batters, hands, league, matchup, state) -> torch.Tensor:
    n = len(state)
    rows = torch.arange(n)
    pitcher_vector = model.pitcher2vec(pitcher)
    batter_vectors = model.batter2vec(batters.flatten(0, 1)).view(n, 9, -1)
    start = formula(pitcher.repeat_interleave(9, 0), batters.flatten(0, 1), league.repeat_interleave(9, 0)).view(n, 9, -1)
    logs = league.clamp_min(1e-5).log()
    situation = matchup[:, None].repeat(1, STATES, 1)
    situation[..., _BY_STATE] = _STATES
    no_batter = steps[:, -1]  # state x next state x runs
    stays = 1 - no_batter.sum((1, 2))
    after = steps[:, :-1].flatten(2)  # state x outcome x (next state, runs)

    alive = torch.zeros(n, STATES, TOP + 1)
    alive[rows, state.long(), 0] = 1
    done = torch.zeros(n, TOP + 1)
    for i in range(BATTERS):
        k = i % 9
        situation[..., MATCHUP.index("batter_left")] = hands[:, k, 0, None]
        situation[..., MATCHUP.index("batter_switch")] = hands[:, k, 1, None]
        same = torch.cat([pitcher_vector, batter_vectors[:, k], logs], 1)[:, None].expand(-1, STATES, -1)
        p = torch.softmax(start[:, k, None] + model.correct(torch.cat([same, situation], 2)), 2) * stays[:, None]
        move = torch.einsum("nso,som->nsm", p, after).view(n, STATES, STATES + 1, MAX_RUNS + 1) + no_batter
        reached = torch.zeros(n, STATES + 1, TOP + 1)
        for scored in range(MAX_RUNS + 1):
            r = torch.einsum("nsr,nst->ntr", alive, move[..., scored])
            reached[..., scored:] += r[..., : TOP + 1 - scored]
            reached[..., TOP] += r[..., TOP + 1 - scored :].sum(-1)
        done += reached[:, END]
        alive = reached[:, :STATES]
        if alive.sum((1, 2)).max() < 1e-3:
            break
        situation[..., MATCHUP.index("batters_faced")] += 1
    return done + alive.sum(1)
