"""PC Score: how much a pitching change raises the chance to win (ADR 0019, 0020, 0026, 0027, 0029, 0037)."""

from __future__ import annotations

import numpy as np

from baseball.features import MATCHUP, WinTable
from baseball.learn.matchup import Matchup
from baseball.learn.runs import TOP, replace_pitcher, run_distribution


BATTERS_PER_INNING = 4.3
REAL_SHARE = 0.75  # of a predicted difference between two pitchers; 2011-2015, scripts/check_outcomes.py (ADR 0032)
MINIMUM_BATTERS = 3  # under the rule three_batter_minimum
# who pitches later: standard deviations from the average of the bullpen, a + b x ln(innings to cover), positive is worse;
# 2011-2015, scripts/check_later_innings.py (ADR 0037)
LATER_QUALITY = (-1.00, 0.63)
LOST_LATER = 0.40  # innings a reliever pitches less in the next four days per inning today; 2011-2015, scripts/check_rest.py


def runs_per_inning(model: Matchup, transitions: np.ndarray, innings: dict, moment, pitcher_id, pitcher, pitcher_left) -> np.ndarray:
    """What these pitchers would allow in a whole inning against the lineup of the moment, late in a tied game."""
    keys = [innings[k][moment].astype(str) for k in ("season", "game_id", "batting_team")] + [pitcher_id.astype(str)]
    joined = np.array([" ".join(k) for k in zip(*keys)])
    _, first, same = np.unique(joined, return_index=True, return_inverse=True)
    x = replace_pitcher(innings, moment[first], pitcher[first], pitcher_left[first])
    x["state"] = np.zeros_like(x["state"])
    for name, value in {"outs": 0, "on_1b": 0, "on_2b": 0, "on_3b": 0, "inning": 7, "lead": 0}.items():
        x["matchup"][:, MATCHUP.index(name)] = value
    return (run_distribution(model, transitions, x) @ np.arange(TOP + 1))[same]


def later_runs(now, later, current, moment, quality, capacity, tomorrow) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Runs allowed in the innings after this one if nobody changes (per moment), and how many more if this
    alternative comes in now (per alternative). Third, per alternative: how much more of the bullpen a change uses
    up, in innings times how much better the pitcher is than the worst alternative.

    Per moment: ``now``, innings left in this half-inning; ``later``, innings to cover after it; ``current``, n x 3,
    the current pitcher's runs per inning, the innings he usually still has in him, and 1 if he is a reliever. Per
    alternative: ``quality``, runs per inning, and ``capacity``, innings he pitches in a game.

    Whoever stays finishes the inning and then goes on for what he usually still has in him, or is replaced before the
    next one: what costs less, with ``tomorrow``, per moment, the value of the third result against a run in this game.
    So a change now gets no credit for what a change after the inning would gain as well. The bullpen pitches the rest. A change takes away what the current
    pitcher had left and what the new one pitches now. Who of the bullpen follows depends on how many innings there are:
    the best for one or two, less than the average for a whole game (LATER_QUALITY).
    """
    n, room = len(now), later.astype(float)
    own, left, reliever = current[:, 0], current[:, 1], current[:, 2]
    best, worst = np.full(n, np.inf), np.full(n, -np.inf)
    np.minimum.at(best, moment, quality)
    np.maximum.at(worst, moment, quality)
    total = [np.bincount(moment, capacity * quality**k, minlength=n) for k in range(3)]

    def follow(innings, sums, low, high):
        """Runs per inning of those who cover so many innings."""
        weight = np.maximum(sums[0], 1e-9)
        mean = sums[1] / weight
        spread = np.sqrt(np.maximum(sums[2] / weight - mean**2, 0))
        level = LATER_QUALITY[0] + LATER_QUALITY[1] * np.log(np.maximum(innings, 0.1))
        return np.clip(mean + spread * level, low, high)

    has = total[0] > 0
    best, worst = np.where(has, best, 0), np.where(has, worst, 0)
    plans = []
    for stays in (np.minimum(np.maximum(left - now, 0), room), np.zeros(n)):
        rest = np.where(has, follow(room - stays, total, best, worst), 0)
        runs = np.where(has, stays * own + (room - stays) * rest, 0)
        plans.append((runs, np.where(has, (room - stays) * (worst - rest) + reliever * (now + stays) * (worst - own), 0)))
    goes_on = plans[0][0] + tomorrow * plans[0][1] <= plans[1][0] + tomorrow * plans[1][1]
    stay, spent = (np.where(goes_on, a, b) for a, b in zip(*plans))

    used = np.minimum(capacity, now[moment])
    others = [t[moment] - used * quality**k for k, t in enumerate(total)]
    alone = others[0] <= 1e-6  # nobody else: he has to go on
    others = [np.where(alone, t[moment], o) for t, o in zip(total, others)]
    rest = follow(room[moment], others, best[moment], worst[moment])
    more = room[moment] * rest - stay[moment]
    worn = room[moment] * (worst[moment] - rest) + now[moment] * (worst[moment] - quality) - spent[moment]
    return stay, more, worn


def may_change(innings: dict[str, np.ndarray]) -> np.ndarray:
    """Whether the rules let the pitcher be replaced now; injuries, which are excepted, are not known."""
    faced = innings["matchup"][:, MATCHUP.index("batters_faced")]
    return ~(innings["three_batter_minimum"] & (faced < MINIMUM_BATTERS) & ~innings["inning_over"].astype(bool))


def pc_score(
    model: Matchup, transitions: np.ndarray, tables: tuple[WinTable, WinTable], innings: dict[str, np.ndarray],
    others: dict[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """For the arrays of ``load_innings`` and ``load_alternatives``; ``tables`` from ``win_tables``.

    One value per alternative: ``each_runs`` and ``each_win`` until the end of the inning; ``each_later``, how many
    more runs are allowed after it because he is used now and the current pitcher is gone; ``each_cost``, the chance
    to win lost by that; ``each_tomorrow``, the chance to win lost in the next days because the bullpen is used more;
    ``each_net`` = REAL_SHARE x (each_win - each_cost - each_tomorrow - win); the parts themselves are not corrected.
    One value per moment: ``runs`` and ``win`` of the current pitcher; ``other_runs`` and ``other_win`` averaged over
    the alternatives; ``pc_score``, the highest each_net (nan without an alternative or if ``allowed``, see ``may_change``, is false), and
    ``average_net``, their average; ``later_runs`` if nobody changes; ``wins``, the chance to win after 0, 1, ... runs allowed.
    """
    values = np.arange(TOP + 1)
    m = {name: innings["matchup"][:, MATCHUP.index(name)] for name in ("inning", "lead", "bats_at_home", "outs")}
    ordinary, with_runner = (
        t.fielding_team_wins(m["inning"], m["bats_at_home"], m["lead"], innings["inning_over"]) for t in tables
    )
    wins = np.where(innings["automatic_runner"][:, None], with_runner, ordinary)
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
    # a run allowed later costs as much on average as one allowed now
    run_value = (now[:, :-1] * (wins[:, :-1] - wins[:, 1:])).sum(1)
    left_now = 1 - m["outs"] / 3
    later = np.maximum(9 - m["inning"], 0)
    every = np.arange(len(now))
    own = runs_per_inning(
        model, transitions, innings, every, innings["pitcher_id"], innings["pitcher"], innings["matchup"][:, MATCHUP.index("pitcher_left")]
    )
    faced = innings["matchup"][:, MATCHUP.index("batters_faced")]
    current = np.column_stack([own, np.maximum(innings["usual_batters"] - faced, 0) / BATTERS_PER_INNING, ~innings["started"]])
    quality = runs_per_inning(model, transitions, innings, moment, others["pitcher_id"], others["pitcher"], others["pitcher_left"])
    tomorrow_run = float(tables[0].at(1, 0, 1) - tables[0].at(1, 0, -1)) / 2  # what a run is worth when a game starts
    tomorrow = LOST_LATER * tomorrow_run / np.maximum(run_value, 1e-6)
    out["later_runs"], extra, worn = later_runs(
        left_now, later, current, moment, quality, others["usual_batters"] / BATTERS_PER_INNING, tomorrow
    )
    out["each_later"] = extra
    out["each_cost"] = extra * run_value[moment]
    out["each_tomorrow"] = LOST_LATER * worn * tomorrow_run
    out["each_net"] = REAL_SHARE * (out["each_win"] - out["each_cost"] - out["each_tomorrow"] - out["win"][moment])
    out["average_net"] = np.bincount(moment, out["each_net"], minlength=len(now)) / count
    out["allowed"] = may_change(innings)
    best = np.full(len(now), -np.inf)
    np.maximum.at(best, moment, out["each_net"])
    out["pc_score"] = np.where(np.isfinite(best) & out["allowed"], best, np.nan)
    return out | {"wins": wins}
