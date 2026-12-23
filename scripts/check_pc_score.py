"""Does the win probability fit the games, and what does PC Score look like? On seasons the model has not seen.

    python scripts/check_pc_score.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON PERCENT_OF_GAMES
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
data = load_innings(con, first, last, percent, walk_offs=True)
result = pc_score(load_matchup_model(models / "matchup"), moves, win_tables(con, trained - 9, trained), data, load_alternatives(con, data))
facts = con.execute(
    """select i.id, case when i.batting_team = 0 then score_home - score_visitor else score_visitor - score_home end as margin,
         next_pitcher != i.pitcher_id as changed
       from inning_point i join game using (season, game_id) join (
         select season, game_id, event_seq, lead(pitcher_id) over (partition by season, game_id, batting_team order by event_seq)
           as next_pitcher from event where is_pa) n using (season, game_id, event_seq) order by i.id"""
).fetchnumpy()
row = np.searchsorted(facts["id"], data["id"])
margin, changed = np.asarray(facts["margin"])[row], np.asarray(facts["changed"])[row].astype(bool)
inning, lead, side = (data["matchup"][:, MATCHUP.index(x)].astype(int) for x in ("inning", "lead", "bats_at_home"))

# the same table without looking at the pitchers: average runs from here
average = np.array([np.bincount(np.minimum(data["runs"][data["state"] == s], 10).astype(int), minlength=11) for s in range(24)])
average = (average / np.maximum(average.sum(1, keepdims=True), 1))[data["state"].astype(int)]
plain = (average * result["wins"]).sum(1)
ok = (margin != 0) & ~np.isnan(result["pc_score"])
won = margin[ok] > 0


def loss(p):
    p = np.clip(p[ok], 1e-4, 1 - 1e-4)
    return -np.where(won, np.log(p), np.log(1 - p)).mean()


print(f"{first}-{last}: {ok.sum():,} moments, trained up to {trained}")
print(f"log loss of the win probability: average pitchers {loss(plain):.4f}, current pitcher {loss(result['win']):.4f}")
print("\nwin probability in tenths: predicted, actual (%)")
for tenth in np.array_split(np.argsort(result["win"][ok]), 10):
    print(f"  {100 * result['win'][ok][tenth].mean():5.1f}  {100 * won[tenth].mean():5.1f}")
pc = 100 * result["pc_score"]
print("\nPC Score, percentage points: " + "  ".join(f"{q}%: {np.nanquantile(pc, q / 100):+.2f}" for q in (1, 10, 50, 90, 99)))
print("\ntenths of PC Score: PC Score, runs now, runs alternatives, share the manager changed (%)")
order = np.flatnonzero(ok)[np.argsort(pc[ok])]
for tenth in np.array_split(order, 10):
    print(f"  {pc[tenth].mean():+.2f}  {result['runs'][tenth].mean():.3f}  {result['other_runs'][tenth].mean():.3f}  {100 * changed[tenth].mean():.1f}")
print("\nby lead in innings 7-9: n, spread of PC Score (10%, 90%), and of the difference in runs")
for name, m in (("one run", abs(lead) <= 1), ("2-3", (abs(lead) >= 2) & (abs(lead) <= 3)), ("4+", abs(lead) >= 4)):
    m = m & ok & (inning >= 7) & (inning <= 9)
    print(f"  {name:8} {m.sum():6,}  {np.quantile(pc[m], 0.1):+.2f} {np.quantile(pc[m], 0.9):+.2f}  "
          f"{np.quantile((result['runs'] - result['other_runs'])[m], 0.1):+.3f} {np.quantile((result['runs'] - result['other_runs'])[m], 0.9):+.3f}")
