"""Training of the matchup model (ADR 0021).

    python -m baseball.learn.matchup WAREHOUSE MODELS --last-season 2015

MODELS has to hold batter2vec and pitcher2vec trained up to the same season.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from baseball.features import MATCHUP, PA_OUTCOMES, create_matchups, load_matchups
from baseball.model.matchup import Matchup, formula, in_parts
from baseball.model.player2vec import Player2Vec, load
from baseball.warehouse import build_id, connect


def fit(
    data: dict[str, np.ndarray], pitcher2vec: Player2Vec, batter2vec: Player2Vec,
    *, epochs: int = 5, batch: int = 8192, seed: int = 0,
) -> Matchup:  # fmt: skip
    torch.manual_seed(seed)
    model = Matchup(pitcher2vec, batter2vec)
    # the player vectors are fixed, so they and the formula are computed once
    x = in_parts(model.encode, data)
    start = in_parts(lambda p, b, lg, _: formula(p, b, lg), data)
    y = torch.from_numpy(data["outcome"])
    for i, column in enumerate(x.T):
        known = column[~torch.isnan(column)].double()
        model.center[i], model.scale[i] = known.mean(), known.std().clamp_min(1e-6)
    steps = epochs * -(-len(y) // batch)
    optimizer = torch.optim.Adam(model.net.parameters(), lr=3e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, steps)
    for _ in range(epochs):
        for rows in torch.randperm(len(y)).split(batch):
            optimizer.zero_grad()
            nn.functional.cross_entropy(start[rows] + model.correct(x[rows]), y[rows]).backward()
            optimizer.step()
            schedule.step()
    return model.eval()


def save(model: Matchup, out: Path, **meta) -> None:
    out.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), out / "weights.pt")
    (out / "meta.json").write_text(json.dumps(meta | {"matchup": MATCHUP, "outcomes": PA_OUTCOMES}, indent=1) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.learn.matchup", description="Train the matchup model.")
    ap.add_argument("warehouse", type=Path)
    ap.add_argument("models", type=Path)
    ap.add_argument("--last-season", type=int, required=True, help="no later season is used")
    args = ap.parse_args()
    vectors = {}
    for kind in ("pitcher", "batter"):
        directory = args.models / f"{kind}2vec"
        trained = json.loads((directory / "meta.json").read_text())["last_season"]
        if trained > args.last_season:
            raise SystemExit(f"{directory} has seen seasons up to {trained}, later than {args.last_season}")
        vectors[kind] = load(directory)
    con = connect(args.warehouse)
    create_matchups(con)
    first = con.execute("select min(season) from league_rate").fetchone()[0]
    data = load_matchups(con, first, args.last_season)
    con.close()
    model = fit(data, vectors["pitcher"], vectors["batter"])
    meta = {"last_season": args.last_season, "rows": len(data["outcome"]), "warehouse": build_id(args.warehouse)}
    save(model, args.models / "matchup", latent=vectors["pitcher"].mean.out_features, **meta)
    print(f"matchup: {len(data['outcome']):,} plate appearances")


if __name__ == "__main__":
    main()
