"""Compare predicted with actual runs in the rest of the inning, on seasons the model has not seen.

    python scripts/check_runs.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON PERCENT_OF_GAMES
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import PA_OUTCOMES, create_matchups, create_pitching_situation, load_innings, run_transitions
from baseball.learn.matchup import load_matchup_model
from baseball.learn.runs import TOP, run_distribution
from baseball.warehouse import connect

warehouse, models = Path(sys.argv[1]), Path(sys.argv[2])
first, last, percent = map(int, sys.argv[3:6])
trained = json.loads((models / "matchup" / "meta.json").read_text())["last_season"]
if trained >= first:
    raise SystemExit(f"the model has seen seasons up to {trained}")
con = connect(warehouse)
create_matchups(con)
create_pitching_situation(con)
moves = run_transitions(con, trained - 9, trained)
data = load_innings(con, first, last, percent)
model = load_matchup_model(models / "matchup")
dist = run_distribution(model, moves, data)
# the same moments with an average pitcher: what knowing the pitcher adds
n = len(PA_OUTCOMES)
pitches = np.nanmean(data["pitcher"][:, n:], axis=0)
average = np.column_stack([data["league"], np.tile(pitches, (len(data["state"]), 1))]).astype("float32")
nobody = run_distribution(model, moves, data | {"pitcher": average})
runs = np.minimum(data["runs"], TOP).astype(int)
state = data["state"].astype(int)
# the average of each state in the tested seasons themselves: no forecast from the state alone can do better
table = np.array([np.bincount(runs[state == s], minlength=TOP + 1) for s in range(24)]) + 1e-9
plain = (table / table.sum(1, keepdims=True))[state]
values = np.arange(TOP + 1)
expected, plain_expected = dist @ values, plain @ values

print(f"{first}-{last}: {len(runs):,} moments, trained up to {trained}")
for name, p in (("state average", plain), ("model, average pitcher", nobody), ("model", dist)):
    log_loss = -np.log(p[np.arange(len(runs)), runs]).mean()
    print(f"{name:23} log loss {log_loss:.4f}  squared error {((p @ values - runs) ** 2).mean():.4f}  mean {(p @ values).mean():.3f}")
print(f"actual mean {runs.mean():.3f}")
print("runs, % predicted/actual  " + "  ".join(f"{k}: {100 * dist[:, k].mean():.1f}/{100 * (runs == k).mean():.1f}" for k in range(5)))
print("\ntenths by how much worse than the state average the model expects: state average, model, actual")
gap = expected - plain_expected
for tenth in np.array_split(np.argsort(gap), 10):
    print(f"  {gap[tenth].mean():+.3f}   {plain_expected[tenth].mean():.3f} {expected[tenth].mean():.3f} {runs[tenth].mean():.3f}")
print("\nby state (outs, runners): n, model, actual")
for s in range(24):
    m = data["state"] == s
    print(f"  {s // 8} {''.join(b if s >> i & 1 else '-' for i, b in enumerate('123'))} {m.sum():7,} {expected[m].mean():.3f} {runs[m].mean():.3f}")
