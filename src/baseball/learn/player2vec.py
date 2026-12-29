"""Pitcher2Vec / Batter2Vec: training of the variational autoencoder (ADR 0015).

    python -m baseball.learn.player2vec WAREHOUSE OUT_DIR --last-season 2025
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from baseball.features import COUNTS, FEATURES, KINDS, create_player_game_records, record_features, record_noise
from baseball.model.player2vec import LATENT, Player2Vec
from baseball.warehouse import build_id, connect

MIN_PA = 150  # a season with fewer plate appearances is mostly noise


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
