"""Were changes better where PC Score said so? See docs/spec/ml.md. About 45 seconds per season at 40 percent of the games.

    python scripts/check_outcomes.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON PERCENT_OF_GAMES

Takes every moment at which the pitcher was changed and as many at which he was not, the latter weighted up. What
happened is the runs in the rest of the inning, turned into win probability with the same table as PC Score:
less noisy than who won. It is compared with the average of the same outs and runners. Managers also change
pitchers for reasons that are not in the records, so this is no experiment.
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import (
    MATCHUP, create_matchups, create_pitching_situation, load_alternatives, load_innings, run_transitions, win_tables,
)  # fmt: skip
from baseball.learn.matchup import load_matchup_model
from baseball.learn.pc_score import pc_score
from baseball.learn.runs import TOP
from baseball.warehouse import connect

warehouse, models = Path(sys.argv[1]), Path(sys.argv[2])
first, last, percent = map(int, sys.argv[3:6])
trained = json.loads((models / "matchup" / "meta.json").read_text())["last_season"]
if trained >= first:
    raise SystemExit(f"the model has seen seasons up to {trained}")
con = connect(warehouse)
create_matchups(con)
create_pitching_situation(con)
moves, tables = run_transitions(con, trained - 9, trained), win_tables(con, trained - 9, trained)
model = load_matchup_model(models / "matchup")
rng = np.random.default_rng(0)
values = np.arange(TOP + 1)


def season_moments(season):
    data = load_innings(con, season, season, percent)
    others = load_alternatives(con, data)
    later = con.execute(
        """select i.id, next_pitcher from inning_point i join (
             select season, game_id, event_seq, lead(pitcher_id) over (partition by season, game_id, batting_team order by event_seq)
               as next_pitcher from event where is_pa and season = ?) n using (season, game_id, event_seq) order by i.id""",
        [season],
    ).fetchnumpy()
    following = np.asarray(later["next_pitcher"])[np.searchsorted(later["id"], data["id"])].astype(str)
    known, changed = following != "None", following != data["pitcher_id"].astype(str)
    runs, state = np.minimum(data["runs"], TOP).astype(int), data["state"].astype(int)
    average = np.array([np.bincount(runs[state == s], minlength=TOP + 1) / max((state == s).sum(), 1) for s in range(24)])[state]

    kept = np.flatnonzero(~changed & known)
    some = rng.choice(kept, min(len(kept), (changed & known).sum()), replace=False)
    use = np.sort(np.r_[np.flatnonzero(changed & known), some])
    row = np.full(len(runs), -1)
    row[use] = np.arange(len(use))
    mine = row[others["moment"]] >= 0
    others = {k: v[mine] for k, v in others.items()}
    others["moment"] = row[others["moment"]]
    r = pc_score(model, moves, tables, {k: v[use] for k, v in data.items()}, others)
    came_in = others["pitcher_id"].astype(str) == following[use][others["moment"]]
    chosen = {k: np.full(len(use), np.nan) for k in ("runs", "win", "cost")}
    for k in chosen:
        chosen[k][others["moment"][came_in]] = r[f"each_{k}"][came_in]
    chosen["cost"][others["moment"][came_in]] += r["each_tomorrow"][came_in]
    base, wins = average[use], r["wins"]
    return {
        "inning": data["matchup"][use][:, MATCHUP.index("inning")], "lead": data["matchup"][use][:, MATCHUP.index("lead")],
        "game": data["game_id"][use].astype(str), "changed": changed[use], "pc": r["pc_score"],
        "weight": np.where(changed[use], 1, len(kept) / len(some)),
        "runs": runs[use] - base @ values, "win": wins[np.arange(len(use)), runs[use]] - (base * wins).sum(1),
        "now_runs": r["runs"] - base @ values, "now_win": r["win"] - (base * wins).sum(1),
        "cost": np.nan_to_num(chosen["cost"]),
        "new_runs": chosen["runs"] - base @ values, "new_win": chosen["win"] - (base * wins).sum(1),
    }  # fmt: skip


parts = [season_moments(s) for s in range(first, last + 1)]
d = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
d = {k: v[~np.isnan(d["pc"])] for k, v in d.items()}
changed, weight, pc = d["changed"], d["weight"], d["pc"]
game = np.unique(d["game"], return_inverse=True)[1]


def fit(name, columns, y, m):
    """Weighted least squares with 95% intervals that allow for moments of one game being alike."""
    x, w = np.column_stack([np.ones(m.sum())] + [c[m] for c in columns]), weight[m][:, None]
    inverse = np.linalg.inv((x * w).T @ x)
    b = inverse @ ((x * w).T @ y[m])
    score = np.zeros((game.max() + 1, x.shape[1]))
    np.add.at(score, game[m], x * w * (y[m] - x @ b)[:, None])
    error = 1.96 * np.sqrt(np.diag(inverse @ (score.T @ score) @ inverse))
    print(f"  {name:42}" + "  ".join(f"{v:+.3f} (±{e:.3f})" for v, e in zip(b[1:], error[1:])))


print(f"{first}-{last}: {len(pc):,} moments, {changed.sum():,} changes, trained up to {trained}")
print("\nslope of what happened on what was predicted; 1 = right, 0 = no use")
known = changed & ~np.isnan(d["new_runs"])
for unit in ("runs", "win"):
    fit(f"{unit}, pitcher who stayed", [d[f"now_{unit}"]], d[unit], ~changed)
    fit(f"{unit}, pitcher who came in", [d[f"new_{unit}"]], d[unit], known)
print("\nwin probability on: prediction for the current pitcher, predicted gain of whoever came in (REAL_SHARE in pc_score)")
gain = np.where(changed, d["new_win"] - d["now_win"], 0)  # not PC Score: that is about the best one, who seldom came in
fit("", [d["now_win"], gain], d["win"], ~np.isnan(gain))
print("\ntenths of PC Score, points: PC Score; win probability against the average when kept, changed; difference")
order = np.argsort(pc)
cuts = np.searchsorted(np.cumsum(weight[order]) / weight.sum(), np.arange(1, 10) / 10)
for tenth in np.split(order, cuts):
    kept, new = (100 * d["win"][tenth][changed[tenth] == c] for c in (False, True))
    error = 1.96 * np.sqrt(kept.var() / len(kept) + new.var() / len(new))
    print(f"  {100 * np.average(pc[tenth], weights=weight[tenth]):+.2f}  {kept.mean():+.2f}  {new.mean():+.2f}  {new.mean() - kept.mean():+.2f} ±{error:.2f}")
print("\nwithin three runs, by inning: changed by the manager %, PC Score above 0, 0.5 and 1 point %")
for i in range(1, 10):
    m = (d["inning"] == i) & (abs(d["lead"]) <= 3)
    shares = [np.average(x[m], weights=weight[m]) for x in (changed, pc > 0, pc > 0.005, pc > 0.01)]
    print(f"  {i}  " + "  ".join(f"{100 * x:5.1f}" for x in shares))

# What following a threshold would be worth: within each band of PC Score the gain is what happened after changes, less
# the predicted costs in later innings and days, minus what happened without. Moments are counted one by one, as if a change
# now left the next ones as they are, so only the comparison of thresholds means something.
thresholds = np.array([0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1, 1.25, 1.5, 2, 2.5, 3])
band = np.digitize(100 * pc, thresholds) - 1
sums = np.zeros((4, game.max() + 1, len(thresholds)))
on = band >= 0
for i, (m, x) in enumerate(((~changed, 1), (~changed, d["win"]), (changed, 1), (changed, d["win"] - d["cost"]))):
    np.add.at(sums[i], (game[m & on], band[m & on]), (weight * x)[m & on])
moments = np.bincount(game, weight)


def worth(times):
    n_kept, kept, n_new, new = np.einsum("g,igt->it", times, sums)
    gain = (new / np.maximum(n_new, 1) - kept / np.maximum(n_kept, 1)) * (n_kept + n_new)
    return 1e4 * np.cumsum(gain[::-1])[::-1] / (times @ moments)


total = worth(np.ones(len(moments)))
again = np.array([worth(np.bincount(rng.integers(0, len(moments), len(moments)), minlength=len(moments)).astype(float)) for _ in range(500)])
half = list(thresholds).index(0.5)
print("\nthreshold, points: moments above it %, total gain per 100 moments (points), minus that of 0.5")
for i, t in enumerate(thresholds):
    error = 1.96 * (again[:, i] - again[:, half]).std()
    print(f"  {t:4.2f}  {100 * weight[100 * pc > t].sum() / weight.sum():5.1f}  {total[i]:+6.1f} ±{1.96 * again[:, i].std():.1f}  {total[i] - total[half]:+.1f} ±{error:.1f}")
