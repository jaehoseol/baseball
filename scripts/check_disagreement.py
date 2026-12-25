"""Where PC Score says change and managers do not. Quoted in docs/spec/ml.md.

    python scripts/check_disagreement.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON PERCENT_OF_GAMES MOMENTS_FILE

About 50 seconds per season at 40 percent of the games. The moments are kept in MOMENTS_FILE (.npz), and read from it
when it exists. Moments are taken as in check_outcomes.py: every change, and as many without one, weighted up.
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import (
    MANAGER, MATCHUP, create_manager_inputs, create_matchups, load_alternatives, load_innings, load_manager_inputs,
    run_transitions, win_tables,
)  # fmt: skip
from baseball.learn.manager import load_manager_model, predict
from baseball.learn.matchup import load_matchup_model
from baseball.learn.pc_score import pc_score
from baseball.learn.runs import TOP
from baseball.warehouse import connect

HIGH, SELDOM = 0.01, 0.1  # PC Score at least one point, managers change at most one time in ten


def collect(warehouse, models, first, last, percent):
    trained = max(json.loads((models / m / "meta.json").read_text())["last_season"] for m in ("matchup", "manager"))
    if trained >= first:
        raise SystemExit(f"the models have seen seasons up to {trained}")
    con = connect(warehouse)
    create_matchups(con)
    create_manager_inputs(con)
    moves, tables = run_transitions(con, trained - 9, trained), win_tables(con, trained - 9, trained)
    model, manager = load_matchup_model(models / "matchup"), load_manager_model(models / "manager")
    con.execute(
        """create temp table worked as select pitcher_id, date, count(*) filter (is_pa) as batters
           from event join game using (season, game_id) where season >= ? group by all""",
        [first],
    )
    rng = np.random.default_rng(0)
    for season in range(first, last + 1):
        data = load_innings(con, season, season, percent)
        others = load_alternatives(con, data)
        asked = load_manager_inputs(con, season, season, percent)
        chance = predict(manager, asked)
        place = {key: i for i, key in enumerate(zip(asked["game_id"], asked["event_seq"]))}
        at = np.array([place[key] for key in zip(data["game_id"], data["event_seq"])])
        label = asked["replaced"][at]
        changed, known = label == 1, ~np.isnan(label)
        runs, state = np.minimum(data["runs"], TOP).astype(int), data["state"].astype(int)
        average = np.array([np.bincount(runs[state == s], minlength=TOP + 1) / max((state == s).sum(), 1) for s in range(24)])
        kept = np.flatnonzero(~changed & known)
        some = rng.choice(kept, min(len(kept), (changed & known).sum()), replace=False)
        use = np.sort(np.r_[np.flatnonzero(changed & known), some])
        row = np.full(len(runs), -1)
        row[use] = np.arange(len(use))
        mine = row[others["moment"]] >= 0
        others = {k: v[mine] for k, v in others.items()}
        others["moment"] = row[others["moment"]]
        data = {k: v[use] for k, v in data.items()}
        r = pc_score(model, moves, tables, data, others)
        order = np.lexsort((r["each_net"], others["moment"]))
        best = np.full(len(use), -1)
        best[others["moment"][order]] = order  # the last one written is the highest
        x = {name: asked["x"][at[use], i] for i, name in enumerate(MANAGER)}
        rest = con.execute(
            f"""select {", ".join(f"coalesce(max(batters) filter (w.date = g.date - {i}), 0)" for i in (1, 2, 3))}
                from (select unnest($i) as i, unnest($g) as game_id, unnest($p) as pitcher_id) t join game g using (game_id)
                left join worked w on w.pitcher_id = t.pitcher_id and w.date between g.date - 3 and g.date - 1
                where g.season = $s group by i order by i""",
            {
                "i": list(range(len(use))), "g": data["game_id"].tolist(), "s": season,
                "p": others["pitcher_id"][best].tolist(),
            },
        ).fetchall()  # fmt: skip
        rest, wins, base = np.array(rest), r["wins"], average[state[use]]
        yield {
            "season": data["season"], "game": data["game_id"].astype(str), "seq": data["event_seq"], "changed": changed[use],
            "weight": np.where(changed[use], 1, len(kept) / len(some)), "manager": chance[at[use]],
            "pc": np.where(best >= 0, r["pc_score"], np.nan),
            "gain": r["each_win"][best] - r["win"], "cost": r["each_cost"][best], "tomorrow": r["each_tomorrow"][best],
            "yesterday": rest[:, 0], "two_ago": rest[:, 1], "three_ago": rest[:, 2],
            "inning": data["matchup"][:, MATCHUP.index("inning")], "lead": x["lead"], "over": data["inning_over"].astype(bool),
            "starter": x["is_starter"] == 1, "faced": x["batters_faced"], "pitches": x["pitches"],
            "usual": x["usual_batters"], "runners": np.where(data["inning_over"], 0, state[use] % 8 > 0),
            "runs_allowed": x["runs_allowed"],
            "win": wins[np.arange(len(use)), runs[use]] - (base * wins).sum(1), "now": r["win"] - (base * wins).sum(1),
        }  # fmt: skip


warehouse, models = Path(sys.argv[1]), Path(sys.argv[2])
first, last, percent = map(int, sys.argv[3:6])
file = Path(sys.argv[6])
if not file.exists():
    parts = []
    for part in collect(warehouse, models, first, last, percent):
        parts.append(part)
        print(part["season"][0], len(part["pc"]), file=sys.stderr, flush=True)
    np.savez(file, **{k: np.concatenate([p[k] for p in parts]) for k in parts[0]})
d = dict(np.load(file))
d = {k: v[~np.isnan(d["pc"])] for k, v in d.items()}
w, pc, chance, changed = d["weight"], d["pc"], d["manager"], d["changed"]
everything = np.ones(len(pc), dtype=bool)


def share(m, of=everything):
    return 100 * w[m & of].sum() / w[of].sum()


print(f"{first}-{last}: {len(pc):,} moments")
print("\nmanagers' probability (columns) by PC Score, % of all moments")
columns = [(0, 0.1), (0.1, 0.5), (0.5, 1.01)]
print("  PC Score, points " + "".join(f"{f'{100 * a:.0f}-{100 * min(b, 1):.0f}%':>9}" for a, b in columns))
for a, b in ((-9, 0), (0, 0.005), (0.005, 0.01), (0.01, 0.02), (0.02, 9)):
    cells = [share((pc >= a) & (pc < b) & (chance >= c) & (chance < e)) for c, e in columns]
    print(f"  {max(100 * a, -99):+5.1f} up          " + "".join(f"{c:9.2f}" for c in cells))

apart = (pc >= HIGH) & (chance < SELDOM)
both = (pc >= HIGH) & (chance >= 0.5)
print(f"\nhigh PC Score, seldom changed: {share(apart):.2f}% of moments, {share(apart, pc >= HIGH):.0f}% of the high scores")
fresh = ~d["starter"] & (d["faced"] < 3)
groups = {
    "starter": d["starter"], "reliever": ~d["starter"], "reliever, fewer than 3 batters so far": fresh,
    "  the same, since 2020, inning going on (not allowed)": fresh & ~d["over"] & (d["season"] >= 2020),
    "inning over": d["over"], "inning going on, bases empty": ~d["over"] & (d["runners"] == 0),
    "inning going on, runners on": ~d["over"] & (d["runners"] == 1),
    "innings 1-3": d["inning"] <= 3, "innings 4-5": (d["inning"] > 3) & (d["inning"] <= 5),
    "innings 6-7": (d["inning"] > 5) & (d["inning"] <= 7), "innings 8 and later": d["inning"] > 7,
    "behind": d["lead"] < 0, "tied": d["lead"] == 0, "ahead by 1-3": (d["lead"] > 0) & (d["lead"] <= 3), "ahead by more": d["lead"] > 3,
    "best alternative pitched yesterday": d["yesterday"] > 0,
    "best alternative pitched both days before": (d["yesterday"] > 0) & (d["two_ago"] > 0),
    "best alternative faced 6 or more yesterday": d["yesterday"] >= 6,
}
print("\nshare of moments %: PC Score high and seldom changed; high and mostly changed; all")
for name, m in groups.items():
    print(f"  {name:54}{share(m, apart):6.1f}{share(m, both):8.1f}{share(m):8.1f}")
print("\nmeans, points: gain in this inning, cost later today, cost in the next days")
for name, m in (("seldom changed", apart), ("mostly changed", both)):
    print(f"  {name}  " + "  ".join(f"{100 * np.average(d[k][m], weights=w[m]):+.2f}" for k in ("gain", "cost", "tomorrow")))

game = np.unique(np.char.add(d["season"].astype(str), d["game"]), return_inverse=True)[1]


def mean(x, m):
    """Weighted mean in points, with a 95% interval that allows for moments of one game being alike."""
    value = np.average(x[m], weights=w[m])
    error = np.sqrt((np.bincount(game[m], w[m] * (x[m] - value)) ** 2).sum()) / w[m].sum()
    return f"{100 * value:+.2f} ±{196 * error:.2f}"


print("\nwin probability against the average of the same outs and runners, points (moments)")
allowed = ~(fresh & ~d["over"] & (d["season"] >= 2020))
for name, m in (("seldom changed", apart), ("seldom changed, change allowed", apart & allowed), ("mostly changed", both)):
    for what, c in (("pitcher kept", ~changed), ("changed", changed)):
        if (m & c).sum() > 100:
            print(f"  {name:31} {what:13} {(m & c).sum():6,}  predicted for the current pitcher {mean(d['now'], m & c)}  happened {mean(d['win'], m & c)}")


def difference(name, m):
    """Changed minus kept, given what was predicted for the current pitcher."""
    x, weight = np.column_stack([np.ones(m.sum()), changed[m], d["now"][m]]), w[m][:, None]
    inverse = np.linalg.inv((x * weight).T @ x)
    b = inverse @ ((x * weight).T @ d["win"][m])
    score = np.zeros((game.max() + 1, 3))
    np.add.at(score, game[m], x * weight * (d["win"][m] - x @ b)[:, None])
    error = 196 * np.sqrt((inverse @ (score.T @ score) @ inverse)[1, 1])
    print(f"  {name:18} {(m & changed).sum():6,} changed, {(m & ~changed).sum():6,} kept  {100 * b[1]:+.2f} ±{error:.2f}")


print("\nhigh, seldom changed, change allowed: changed minus kept in this inning, points")
difference("all", apart & allowed)
for name, a, b in (("innings 1-3", 0, 3), ("innings 4-5", 3, 5), ("innings 6-7", 5, 7), ("innings 8 and later", 7, 99)):
    difference(name, apart & allowed & (d["inning"] > a) & (d["inning"] <= b))
