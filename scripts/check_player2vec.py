"""Does a player vector keep what is repeatable about a player?

    python scripts/check_player2vec.py WAREHOUSE [LAST_TRAINING_SEASON] [LATENT ...]

Each later player-season is split into two halves by game. The vector of one half has to
predict the record of the other half. "record" does the same from the uncompressed record,
"linear" from as many principal components. Errors are in units of the feature's variance.
"""

import sys

import numpy as np
import torch

from baseball.features import COUNTS, FEATURES, KINDS, create_player_game_records, record_features, record_noise
from baseball.learn.player2vec import fit, season_records
from baseball.model.player2vec import LATENT
from baseball.warehouse import connect


def halves(con, kind: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    sums = ", ".join(f"sum({c})" for c in COUNTS)
    sql = f"""with h as (select season, person_id, hash(game_id) % 2 as half, {sums} from {kind}_game_record
        where season >= 1988 group by all having sum(pa) >= 150)
      select a.*, b.* from h a join h b using (season, person_id) where a.half = 0 and b.half = 1
      order by a.season, a.person_id"""
    rows = np.array([[r[0], *r[3:]] for r in con.execute(sql).fetchall()], dtype=object)
    n = len(COUNTS)
    a, b = rows[:, 1 : 1 + n].astype(float), rows[:, -n:].astype(float)
    a, b = record_features(a), record_features(b)
    ok = ~(np.isnan(a).any(1) | np.isnan(b).any(1))
    return rows[ok, 0].astype(int), a[ok], b[ok]


def error(x, y, train) -> float:
    x = np.column_stack([x, np.ones(len(x))])
    w, *_ = np.linalg.lstsq(x[train], y[train], rcond=None)
    return float(((x[~train] @ w - y[~train]) ** 2).mean())


def main(warehouse: str, last: int = 2015, *latents: int) -> None:
    con = connect(warehouse)
    create_player_game_records(con)
    for kind in KINDS:
        season, a, b = halves(con, kind)
        train = season <= last
        mean, std = a[train].mean(0), a[train].std(0)
        za, zb = (a - mean) / std, (b - mean) / std
        components = np.linalg.svd(za[train], full_matrices=False)[2]
        print(f"{kind}: {train.sum()} player-seasons up to {last}, {(~train).sum()} later ones tested")
        print(f"  nothing known {error(np.zeros((len(za), 1)), zb, train):.3f}   record {error(za, zb, train):.3f}")
        counts = season_records(con, kind, last)
        for latent in latents or (LATENT,):
            model = fit(record_features(counts), record_noise(counts), latent=latent)
            with torch.no_grad():
                z, known = model._normalise(torch.tensor(a, dtype=torch.float32))
                vectors, log_var = model._encode(z, known)
                kl = 0.5 * (vectors**2 + log_var.exp() - 1 - log_var).mean(0)
            linear = error(za @ components[:latent].T, zb, train)
            print(
                f"  {latent:2} dimensions: vae {error(vectors.numpy(), zb, train):.3f}   linear {linear:.3f}"
                f"   dimensions in use {(kl > 0.05).sum().item()}   (trained on {len(counts):,})"
            )


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:]))
