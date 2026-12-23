"""How a plate appearance between this pitcher and this batter ends (ADR 0021).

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
from baseball.learn.player2vec import Player2Vec, load
from baseball.warehouse import build_id, connect

N = len(PA_OUTCOMES)
INPUTS = ("pitcher", "batter", "league", "matchup")


def formula(pitcher: torch.Tensor, batter: torch.Tensor, league: torch.Tensor) -> torch.Tensor:
    """Log probabilities from the rates alone: pitcher x batter / league, scaled to add up to one."""
    log = [x[:, :N].clamp_min(1e-5).log() for x in (pitcher, batter, league)]
    return torch.log_softmax(log[0] + log[1] - log[2], dim=1)


class Matchup(nn.Module):
    """The formula, corrected by a network that sees both player vectors and the situation."""

    def __init__(self, pitcher2vec: Player2Vec, batter2vec: Player2Vec):
        super().__init__()
        self.pitcher2vec, self.batter2vec = pitcher2vec.requires_grad_(False), batter2vec.requires_grad_(False)
        n = pitcher2vec.mean.out_features + batter2vec.mean.out_features + N + len(MATCHUP)
        self.net = nn.Sequential(nn.Linear(n, 128), nn.ReLU(), nn.Linear(128, 64), nn.ReLU(), nn.Linear(64, N))
        nn.init.zeros_(self.net[4].weight)  # start from the formula
        nn.init.zeros_(self.net[4].bias)
        # normalisation is part of the model: serving cannot get it wrong
        self.register_buffer("center", torch.zeros(n))
        self.register_buffer("scale", torch.ones(n))

    def encode(self, pitcher, batter, league, matchup) -> torch.Tensor:
        logs = league.clamp_min(1e-5).log()
        return torch.cat([self.pitcher2vec(pitcher), self.batter2vec(batter), logs, matchup], dim=1)

    def correct(self, encoded: torch.Tensor) -> torch.Tensor:
        z = (encoded - self.center) / self.scale
        return self.net(torch.where(torch.isnan(z), 0.0, z).clamp(-6, 6))

    def forward(self, pitcher, batter, league, matchup) -> torch.Tensor:
        """Log probabilities of PA_OUTCOMES."""
        correction = self.correct(self.encode(pitcher, batter, league, matchup))
        return torch.log_softmax(formula(pitcher, batter, league) + correction, dim=1)


def _in_parts(function, data: dict[str, np.ndarray], part: int = 200_000) -> torch.Tensor:
    x = [torch.from_numpy(data[k]) for k in INPUTS]
    with torch.no_grad():
        return torch.cat([function(*(a[i : i + part] for a in x)) for i in range(0, len(x[0]), part)])


def predict(model: Matchup, data: dict[str, np.ndarray]) -> torch.Tensor:
    return _in_parts(model, data)


def fit(
    data: dict[str, np.ndarray], pitcher2vec: Player2Vec, batter2vec: Player2Vec,
    *, epochs: int = 5, batch: int = 8192, seed: int = 0,
) -> Matchup:  # fmt: skip
    torch.manual_seed(seed)
    model = Matchup(pitcher2vec, batter2vec)
    # the player vectors are fixed, so they and the formula are computed once
    x = _in_parts(model.encode, data)
    start = _in_parts(lambda p, b, lg, _: formula(p, b, lg), data)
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


def load_matchup_model(directory: Path) -> Matchup:
    meta = json.loads((directory / "meta.json").read_text())
    if tuple(meta["matchup"]) != MATCHUP or tuple(meta["outcomes"]) != PA_OUTCOMES:
        raise ValueError(f"{directory} was trained on other inputs or outcomes")
    model = Matchup(Player2Vec(meta["latent"]), Player2Vec(meta["latent"]))
    model.load_state_dict(torch.load(directory / "weights.pt", weights_only=True))
    return model.eval()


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
