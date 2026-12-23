"""When a manager did change the pitcher, do the predictions for the old and the new one fit what happened?

    python scripts/check_alternatives.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON PERCENT_OF_GAMES
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import create_matchups, create_pitching_situation, load_alternatives, load_innings, run_transitions
from baseball.learn.matchup import load_matchup_model
from baseball.learn.runs import TOP, replace_pitcher, run_distribution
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
others = load_alternatives(con, data)
model = load_matchup_model(models / "matchup")
later = con.execute(
    """select i.id, n.next_pitcher from inning_point i join (
         select season, game_id, event_seq, lead(pitcher_id) over (partition by season, game_id, batting_team order by event_seq)
           as next_pitcher from event where is_pa) n using (season, game_id, event_seq) order by i.id"""
).fetchnumpy()
following = np.asarray(later["next_pitcher"])[np.searchsorted(later["id"], data["id"])]
changed = following != data["pitcher_id"]
values = np.arange(TOP + 1)
runs = np.minimum(data["runs"], TOP)
size = np.bincount(others["moment"], minlength=len(runs))
print(f"{first}-{last}: {len(runs):,} moments, {size.mean():.1f} alternatives each, none at {100 * (size == 0).mean():.1f}%")

chosen = others["pitcher_id"] == following[others["moment"]]  # the alternative who did come in
print(f"changes: {changed.sum():,}, by one of the alternatives {100 * chosen.sum() / changed.sum():.1f}%")
at = others["moment"][chosen]
old = run_distribution(model, moves, {k: v[at] for k, v in data.items()}) @ values
new = run_distribution(model, moves, replace_pitcher(data, at, others["pitcher"][chosen], others["pitcher_left"][chosen])) @ values
over = data["inning_over"][at]
for name, m in (("between innings", over), ("during an inning", ~over)):
    print(f"{name:17} n {m.sum():6,}  old pitcher {old[m].mean():.3f}  new pitcher {new[m].mean():.3f}  actual (new) {runs[at][m].mean():.3f}")

rng = np.random.default_rng(0)
some = np.sort(rng.choice(len(runs), min(12000, len(runs)), replace=False))
use = np.isin(others["moment"], some)
moment = others["moment"][use]
risk = run_distribution(model, moves, replace_pitcher(data, moment, others["pitcher"][use], others["pitcher_left"][use])) @ values
now = np.full(len(runs), np.nan)
now[some] = run_distribution(model, moves, {k: v[some] for k, v in data.items()}) @ values
best = np.full(len(runs), np.inf)
np.minimum.at(best, moment, risk)
total = np.bincount(moment, risk, minlength=len(runs))
with np.errstate(invalid="ignore"):
    mean = total / size
m = np.isfinite(best) & ~np.isnan(now)
print(f"\nall moments ({m.sum():,}): current {now[m].mean():.3f}, average alternative {mean[m].mean():.3f}, best alternative {best[m].mean():.3f}")
print(f"best alternative safer than the current pitcher at {100 * (best[m] < now[m]).mean():.0f}%, average one at {100 * (mean[m] < now[m]).mean():.0f}%")
print("\ntenths by current minus best alternative: difference, share the manager changed (%)")
gap = (now - best)[m]
for tenth in np.array_split(np.argsort(gap), 10):
    print(f"  {gap[tenth].mean():+.3f}  {100 * changed[m][tenth].mean():.1f}")
