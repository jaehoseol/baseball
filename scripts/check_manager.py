"""How well the manager reference matches what managers did later. Quoted in docs/spec/ml.md.

    python scripts/check_manager.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON [PERCENT]
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features.manager import MANAGER, create_manager_inputs, load_manager_inputs
from baseball.learn.manager import load_manager_model, predict
from baseball.warehouse import connect

models, first, last = Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
trained = json.loads((models / "manager" / "meta.json").read_text())["last_season"]
if trained >= first:
    raise SystemExit(f"the model has seen seasons up to {trained}")
con = connect(sys.argv[1])
create_manager_inputs(con)
data = load_manager_inputs(con, first, last, int(sys.argv[5]) if len(sys.argv) > 5 else 100)
known = ~np.isnan(data["replaced"])
p, y = predict(load_manager_model(models / "manager"), data)[known], data["replaced"][known]
column = {name: data["x"][known, i] for i, name in enumerate(MANAGER)}
season = data["season"][known]


def loss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))


def auc(p, y):
    order = np.argsort(p, kind="stable")
    values, group = np.unique(p[order], return_inverse=True)
    end = np.cumsum(np.bincount(group))
    rank = (end - (np.bincount(group) - 1) / 2)[group]
    ones = y[order] == 1
    n = ones.sum()
    return (rank[ones].sum() - n * (n + 1) / 2) / (n * (len(y) - n))


print(f"{first}-{last}: {len(y):,} moments, {int(y.sum()):,} changes, trained up to {trained}")
print(f"log loss {loss(p, y):.4f} (always the average: {loss(np.full(len(y), y.mean()), y):.4f}), AUC {auc(p, y):.4f}")
print("\nprobability: moments, predicted %, changed %")
edges = [0, 0.01, 0.03, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.01]
for a, b in zip(edges[:-1], edges[1:]):
    m = (p >= a) & (p < b)
    if m.any():
        print(f"  {a:.2f}-{min(b, 1):.2f}  {m.sum():8,}  {100 * p[m].mean():5.1f}  {100 * y[m].mean():5.1f}")
print("\ninning: predicted %, changed %, AUC")
for i in range(1, 10):
    m = column["inning"] == i
    print(f"  {i}  {100 * p[m].mean():5.1f}  {100 * y[m].mean():5.1f}  {auc(p[m], y[m]):.3f}")
print("\npitcher, half-inning: predicted %, changed %, AUC")
for name, starter in (("starter", 1), ("reliever", 0)):
    for when, over in (("over", 1), ("going on", 0)):
        m = (column["is_starter"] == starter) & (column["inning_over"] == over)
        print(f"  {name:8} {when:8}  {100 * p[m].mean():5.1f}  {100 * y[m].mean():5.1f}  {auc(p[m], y[m]):.3f}")
print("\nseason: predicted %, changed %, AUC")
for s in np.unique(season):
    m = season == s
    print(f"  {s}  {100 * p[m].mean():5.2f}  {100 * y[m].mean():5.2f}  {auc(p[m], y[m]):.3f}")
