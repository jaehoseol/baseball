"""Pitcher2Vec / Batter2Vec: a variational autoencoder over a player's record (ADR 0015)."""

from __future__ import annotations

import json
from pathlib import Path

import torch
from torch import nn

from baseball.features import FEATURES

LATENT = 8


class Player2Vec(nn.Module):
    def __init__(self, latent: int = LATENT):
        super().__init__()
        n = len(FEATURES)
        self.encoder = nn.Sequential(nn.Linear(n + 1, 64), nn.ReLU(), nn.Linear(64, 32), nn.ReLU())
        self.mean = nn.Linear(32, latent)
        self.log_var = nn.Linear(32, latent)
        self.decoder = nn.Sequential(
            nn.Linear(latent, 32), nn.ReLU(), nn.Linear(32, 64), nn.ReLU(), nn.Linear(64, n)
        )
        # normalisation is part of the model: serving cannot get it wrong
        self.register_buffer("center", torch.zeros(n))
        self.register_buffer("scale", torch.ones(n))

    def _normalise(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        known = ~torch.isnan(x)
        return torch.where(known, (x - self.center) / self.scale, 0.0), known

    def _encode(self, z: torch.Tensor, known: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        pitches_known = known[:, FEATURES.index("pitches_per_pa")].to(z.dtype)
        h = self.encoder(torch.cat([z, pitches_known[:, None]], dim=1))
        return self.mean(h), self.log_var(h).clamp(-10, 10)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Raw features (nan = unknown) to player vectors."""
        return self._encode(*self._normalise(x))[0]

    def decode(self, vector: torch.Tensor) -> torch.Tensor:
        """Player vectors back to raw features."""
        return self.decoder(vector) * self.scale + self.center

    def loss(self, x: torch.Tensor, noise: torch.Tensor) -> torch.Tensor:
        """``noise`` is the sampling variance of ``x``.

        It has to be given: a model that learns it calls every trait that shows in a single
        feature noise, and leaves most of the vector unused.
        """
        z, known = self._normalise(x)
        mean, log_var = self._encode(z, known)
        out = self.decoder(mean + torch.randn_like(mean) * torch.exp(0.5 * log_var))
        reconstruction = 0.5 * (out - z) ** 2 * self.scale**2 / torch.where(known, noise, 1.0)
        kl = 0.5 * (mean**2 + log_var.exp() - 1 - log_var)
        return ((reconstruction * known).sum(1) + kl.sum(1)).mean()


def load(directory: Path) -> Player2Vec:
    meta = json.loads((directory / "meta.json").read_text())
    if tuple(meta["features"]) != FEATURES:
        raise ValueError(f"{directory} was trained on other features: {meta['features']}")
    model = Player2Vec(meta["latent"])
    model.load_state_dict(torch.load(directory / "weights.pt", weights_only=True))
    return model.eval()
