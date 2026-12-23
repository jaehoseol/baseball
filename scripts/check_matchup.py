"""Score the matchup model on seasons it has not seen.

    python scripts/check_matchup.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch

from baseball.features import PA_OUTCOMES, create_matchups, load_matchups
from baseball.learn.matchup import INPUTS, formula, load_matchup_model, predict
from baseball.warehouse import connect

warehouse, models, first, last = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
trained = json.loads((models / "matchup" / "meta.json").read_text())["last_season"]
if trained >= first:
    raise SystemExit(f"the model has seen seasons up to {trained}")
con = connect(warehouse)
create_matchups(con)
data = load_matchups(con, first, last)
y = torch.from_numpy(data["outcome"])
pitcher, batter, league = (torch.from_numpy(data[k]) for k in INPUTS[:3])


def loss(log_p: torch.Tensor) -> float:
    return -log_p[torch.arange(len(y)), y].mean().item()


log_p = predict(load_matchup_model(models / "matchup"), data)
print(f"{first}-{last}: {len(y):,} plate appearances, trained up to {trained}")
print(f"log loss: league {loss(league.clamp_min(1e-5).log()):.4f}, "
      f"formula {loss(formula(pitcher, batter, league)):.4f}, model {loss(log_p):.4f}")  # fmt: skip
p = log_p.exp().numpy()
print("\npredicted and actual rate (%), all plate appearances and the tenth with the highest prediction")
for i, name in enumerate(PA_OUTCOMES):
    hit = data["outcome"] == i
    top = p[:, i] >= np.quantile(p[:, i], 0.9)
    print(f"{name:7} {100 * p[:, i].mean():6.2f} {100 * hit.mean():6.2f}   {100 * p[top, i].mean():6.2f} {100 * hit[top].mean():6.2f}")
