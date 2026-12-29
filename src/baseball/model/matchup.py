"""How a plate appearance between this pitcher and this batter ends (ADR 0021)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from baseball.features import MATCHUP, PA_OUTCOMES
from baseball.model.player2vec import Player2Vec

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


def in_parts(function, data: dict[str, np.ndarray], part: int = 200_000) -> torch.Tensor:
    x = [torch.from_numpy(data[k]) for k in INPUTS]
    with torch.no_grad():
        return torch.cat([function(*(a[i : i + part] for a in x)) for i in range(0, len(x[0]), part)])


def predict(model: Matchup, data: dict[str, np.ndarray]) -> torch.Tensor:
    return in_parts(model, data)


def load_matchup_model(directory: Path) -> Matchup:
    meta = json.loads((directory / "meta.json").read_text())
    if tuple(meta["matchup"]) != MATCHUP or tuple(meta["outcomes"]) != PA_OUTCOMES:
        raise ValueError(f"{directory} was trained on other inputs or outcomes")
    model = Matchup(Player2Vec(meta["latent"]), Player2Vec(meta["latent"]))
    model.load_state_dict(torch.load(directory / "weights.pt", weights_only=True))
    return model.eval()
