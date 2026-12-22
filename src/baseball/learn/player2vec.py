"""Pitcher2Vec / Batter2Vec: a variational autoencoder over a player's record (ADR 0015).

    python -m baseball.learn.player2vec WAREHOUSE OUT_DIR --last-season 2025
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from baseball.features import COUNTS, FEATURES, KINDS, create_player_game_records, record_features, record_noise
from baseball.warehouse import build_id, connect

LATENT = 8
MIN_PA = 150  # a season with fewer plate appearances is mostly noise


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


def fit(
    x: np.ndarray, noise: np.ndarray, *, latent: int = LATENT, epochs: int = 60, batch: int = 256, seed: int = 0
) -> Player2Vec:
    torch.manual_seed(seed)
    model = Player2Vec(latent)
    model.center.copy_(torch.tensor(np.nanmean(x, axis=0)))
    model.scale.copy_(torch.tensor(np.nanstd(x, axis=0)))
    data, variance = torch.tensor(x, dtype=torch.float32), torch.tensor(noise, dtype=torch.float32)
    steps = epochs * -(-len(data) // batch)
    optimizer = torch.optim.Adam(model.parameters(), lr=2e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, steps)
    for _ in range(epochs):
        for rows in torch.randperm(len(data)).split(batch):
            optimizer.zero_grad()
            model.loss(data[rows], variance[rows]).backward()
            optimizer.step()
            schedule.step()
    return model.eval()


def season_records(con, kind: str, last_season: int, min_pa: int = MIN_PA) -> np.ndarray:
    """One row of COUNTS per player and season, up to and including ``last_season``."""
    sums = ", ".join(f"sum({c})" for c in COUNTS)
    rows = con.execute(
        f"select {sums} from {kind}_game_record where season <= ? group by season, person_id "
        "having sum(pa) >= ? order by season, person_id",
        [last_season, min_pa],
    ).fetchall()
    return np.array(rows, dtype=float)


def save(model: Player2Vec, out: Path, **meta) -> None:
    out.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), out / "weights.pt")
    meta |= {"features": FEATURES, "latent": model.mean.out_features}
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


def load(directory: Path) -> Player2Vec:
    meta = json.loads((directory / "meta.json").read_text())
    if tuple(meta["features"]) != FEATURES:
        raise ValueError(f"{directory} was trained on other features: {meta['features']}")
    model = Player2Vec(meta["latent"])
    model.load_state_dict(torch.load(directory / "weights.pt", weights_only=True))
    return model.eval()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.learn.player2vec", description="Train both player vectors.")
    ap.add_argument("warehouse", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--last-season", type=int, required=True, help="no later season is used")
    args = ap.parse_args()
    con = connect(args.warehouse)
    create_player_game_records(con)
    for kind in KINDS:
        counts = season_records(con, kind, args.last_season)
        model = fit(record_features(counts), record_noise(counts))
        meta = {"kind": kind, "last_season": args.last_season, "rows": len(counts), "warehouse": build_id(args.warehouse)}
        save(model, args.out / f"{kind}2vec", **meta)
        print(f"{kind}2vec: {len(counts):,} player-seasons")


if __name__ == "__main__":
    main()
