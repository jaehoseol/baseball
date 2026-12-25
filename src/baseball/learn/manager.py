"""How likely managers were to change the pitcher at this moment (ADR 0019, 0030). A reference, not PC Score.

    python -m baseball.learn.manager WAREHOUSE MODELS --last-season 2015
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from baseball.features.manager import MANAGER, create_manager_inputs, load_manager_inputs
from baseball.warehouse import build_id, connect

HIDDEN = 128


class Manager(nn.Module):
    """Reads one side's plate appearances in order; the answer at each uses only that one and those before."""

    def __init__(self):
        super().__init__()
        n = len(MANAGER)
        # normalisation is part of the model: serving cannot get it wrong
        self.register_buffer("center", torch.zeros(n))
        self.register_buffer("scale", torch.ones(n))
        self.lstm = nn.LSTM(2 * n, HIDDEN, batch_first=True)
        self.out = nn.Sequential(nn.Linear(HIDDEN + 2 * n, 64), nn.ReLU(), nn.Linear(64, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Log odds of a change; ``x`` is sides x plate appearances x MANAGER, nan for unknown."""
        unknown = torch.isnan(x)
        z = torch.where(unknown, 0.0, (x - self.center) / self.scale).clamp(-6, 6)
        z = torch.cat([z, unknown.float()], dim=2)
        return self.out(torch.cat([self.lstm(z)[0], z], dim=2))[..., 0]


def _batches(side: np.ndarray, size: int, rng: np.random.Generator | None = None):
    """Row numbers (sides x longest) and which of them are real; sides of similar length go together."""
    start = np.flatnonzero(np.diff(side, prepend=-1))
    length = np.diff(np.append(start, len(side)))
    ids = np.arange(len(start)) if rng is None else rng.permutation(len(start))
    batches = []
    for a in range(0, len(ids), size * 50):
        part = ids[a : a + size * 50]
        part = part[np.argsort(length[part])]
        batches += [part[i : i + size] for i in range(0, len(part), size)]
    for i in range(len(batches)) if rng is None else rng.permutation(len(batches)):
        n = length[batches[i]][:, None]
        step = np.arange(n.max())
        yield torch.from_numpy(start[batches[i]][:, None] + np.minimum(step, n - 1)), torch.from_numpy(step < n)


def predict(model: Manager, data: dict[str, np.ndarray]) -> np.ndarray:
    """The probability of a change after each plate appearance."""
    x, out = torch.from_numpy(data["x"]), np.zeros(len(data["x"]))
    with torch.no_grad():
        for rows, real in _batches(data["side"], 512):
            out[rows[real].numpy()] = torch.sigmoid(model(x[rows])[real]).numpy()
    return out


def fit(data: dict[str, np.ndarray], *, epochs: int = 6, batch: int = 128, seed: int = 0) -> Manager:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = Manager()
    x, y = torch.from_numpy(data["x"]), torch.from_numpy(data["replaced"])
    for i in range(x.shape[1]):
        known = x[:, i][~torch.isnan(x[:, i])].double()
        if len(known) > 1:
            model.center[i], model.scale[i] = known.mean(), known.std().clamp_min(1e-6)
    sides = int(data["side"][-1]) + 1
    optimizer = torch.optim.Adam(model.parameters(), lr=2e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs * (sides // batch + sides // (batch * 50) + 2))
    for _ in range(epochs):
        for rows, real in _batches(data["side"], batch, rng):
            real &= ~torch.isnan(y[rows])
            if not real.any():
                continue
            optimizer.zero_grad()
            nn.functional.binary_cross_entropy_with_logits(model(x[rows])[real], y[rows][real]).backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
    return model.eval()


def save(model: Manager, out: Path, **meta) -> None:
    out.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), out / "weights.pt")
    (out / "meta.json").write_text(json.dumps(meta | {"inputs": MANAGER}, indent=1) + "\n")


def load_manager_model(directory: Path) -> Manager:
    meta = json.loads((directory / "meta.json").read_text())
    if tuple(meta["inputs"]) != MANAGER:
        raise ValueError(f"{directory} was trained on other inputs")
    model = Manager()
    model.load_state_dict(torch.load(directory / "weights.pt", weights_only=True))
    return model.eval()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.learn.manager", description="Train the manager reference.")
    ap.add_argument("warehouse", type=Path)
    ap.add_argument("models", type=Path)
    ap.add_argument("--last-season", type=int, required=True, help="no later season is used")
    ap.add_argument("--percent", type=int, default=20, help="share of the games to train on")
    args = ap.parse_args()
    con = connect(args.warehouse)
    create_manager_inputs(con)
    first = con.execute("select min(season) from event").fetchone()[0]
    data = load_manager_inputs(con, first, args.last_season, args.percent)
    con.close()
    model = fit(data)
    meta = {"last_season": args.last_season, "percent": args.percent, "rows": len(data["side"])}
    save(model, args.models / "manager", warehouse=build_id(args.warehouse), **meta)
    print(f"manager: {len(data['side']):,} plate appearances")


if __name__ == "__main__":
    main()
