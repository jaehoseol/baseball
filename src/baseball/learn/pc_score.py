"""PC Score: how much a pitching change raises the chance to win (ADR 0019, 0020, 0024)."""

from __future__ import annotations

import numpy as np

from baseball.features import AUTOMATIC_RUNNER, MATCHUP, WinTable
from baseball.learn.matchup import Matchup
from baseball.learn.runs import TOP, replace_pitcher, run_distribution


def pc_score(
    model: Matchup, transitions: np.ndarray, tables: tuple[WinTable, WinTable], innings: dict[str, np.ndarray],
    others: dict[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """For the arrays of ``load_innings`` and ``load_alternatives``; ``tables`` from ``win_tables``.

    One value per moment: ``runs`` and ``win`` of the current pitcher, ``other_runs`` and ``other_win`` averaged
    over the alternatives, and ``pc_score`` = other_win - win (nan without an alternative). One value per
    alternative: ``each_runs`` and ``each_win``, to say who should come in. ``wins``: the chance to win
    after 0, 1, ... runs allowed.
    """
    values = np.arange(TOP + 1)
    m = {name: innings["matchup"][:, MATCHUP.index(name)] for name in ("inning", "lead", "bats_at_home")}
    before, since = (
        t.fielding_team_wins(m["inning"], m["bats_at_home"], m["lead"], innings["inning_over"]) for t in tables
    )
    wins = np.where((innings["season"] >= AUTOMATIC_RUNNER)[:, None], since, before)
    now = run_distribution(model, transitions, innings)
    moment = others["moment"]
    out = {"runs": now @ values, "win": (now * wins).sum(1)}
    fresh = np.empty((len(moment), TOP + 1), dtype="float32")
    for i in range(0, len(moment), 50_000):
        part = slice(i, i + 50_000)
        replaced = replace_pitcher(innings, moment[part], others["pitcher"][part], others["pitcher_left"][part])
        fresh[part] = run_distribution(model, transitions, replaced)
    out["each_runs"], out["each_win"] = fresh @ values, (fresh * wins[moment]).sum(1)
    count = np.bincount(moment, minlength=len(now)).astype(float)
    count[count == 0] = np.nan
    for name in ("runs", "win"):
        out[f"other_{name}"] = np.bincount(moment, out[f"each_{name}"], minlength=len(now)) / count
    out["pc_score"] = out["other_win"] - out["win"]
    return out | {"wins": wins}
