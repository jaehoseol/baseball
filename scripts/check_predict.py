"""Does a past moment entered by hand get the same answer as in the batch calculation? About two minutes, most of it for the batch.

    python scripts/check_predict.py WAREHOUSE MODELS DATE [DATE ...]

Every moment of the games on these days is written as a Situation; its inputs are compared, and every third one is
also scored on its own. Double-headers are left
out: the prepared data are those of the morning.
"""

import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

from baseball.features import MATCHUP, create_matchups, create_pitching_situation, load_alternatives, load_innings, run_transitions, win_tables
from baseball.model.matchup import load_matchup_model
from baseball.model.pc_score import pc_score
from baseball.predict.score import model_inputs, score
from baseball.predict.situation import Situation
from baseball.predict.snapshot import TABLE_SEASONS, Snapshot, prepare
from baseball.warehouse import connect

warehouse, models, dates = Path(sys.argv[1]), Path(sys.argv[2]), [dt.date.fromisoformat(d) for d in sys.argv[3:]]
trained = json.loads((models / "matchup" / "meta.json").read_text())["last_season"]
model = load_matchup_model(models / "matchup")
con = connect(warehouse)
create_matchups(con)
create_pitching_situation(con)
span = trained - TABLE_SEASONS + 1, trained
moves, tables = run_transitions(con, *span), win_tables(con, *span)
INNING, LEAD = MATCHUP.index("inning"), MATCHUP.index("lead")
worst, moments, scored, same_best = {}, 0, 0, 0


def differ(name, a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    assert a.shape == b.shape and (np.isnan(a) == np.isnan(b)).all(), (name, a, b)
    worst[name] = max(worst.get(name, 0), float(np.nan_to_num(abs(a - b)).max(initial=0)))


for date in dates:
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Snapshot.read(prepare(warehouse, date, trained, Path(directory)))
    for game, visitor, home in con.execute("select game_id, visitor, home from game where date = ? and number = 0 order by 1", [date]).fetchall():
        data = load_innings(con, date.year, date.year, walk_offs=True, game=game)
        others = load_alternatives(con, data)
        batch = pc_score(model, moves, tables, data, others)
        entered = con.execute(
            "select batting_team, pitcher_id, min(event_seq) from event where season = ? and game_id = ? group by all", [date.year, game]
        ).fetchall()
        lineup = con.execute(
            "select team, batting_order, event_seq, person_id from lineup where season = ? and game_id = ? and batting_order > 0 order by entry_seq",
            [date.year, game],
        ).fetchall()
        slots = dict(con.execute("select event_seq, next_slot from pitching_situation where season = ? and game_id = ?", [date.year, game]).fetchall())
        for i in range(len(data["id"])):
            if data["batting_team"][i] == 1 and not data["inning_over"][i] and data["matchup"][i, INNING] >= 9 and data["matchup"][i, LEAD] < 0:
                continue  # the game has just ended
            seq, side, m = data["event_seq"][i], int(data["batting_team"][i]), dict(zip(MATCHUP, data["matchup"][i]))
            bats = {order: who for team, order, at, who in lineup if team == side and at <= seq}
            lead, state = int(m["lead"]) * (1 if side == 0 else -1), int(data["state"][i])
            s = Situation(
                date=date, visitor=visitor, home=home, inning=int(m["inning"]), half="bottom" if side else "top",
                score_visitor=max(-lead, 0), score_home=max(lead, 0), lineup=tuple(bats[k] for k in range(1, 10)), slot=int(slots[seq]),
                pitcher=str(data["pitcher_id"][i]), pitcher_started=bool(data["started"][i]), pitcher_batters_faced=int(m["batters_faced"]),
                pitcher_runs_allowed=int(m["runs_allowed"]), outs=state // 8, runners=tuple(b for b in (1, 2, 3) if state >> (b - 1) & 1),
                moment="before_own_batting" if data["inning_over"][i] else "mid_inning",
                already_out=tuple(p for team, p, at in entered if team == side and at <= seq and p != data["pitcher_id"][i]),
            )  # fmt: skip
            mine, theirs, about = model_inputs(s, snapshot)
            for name in mine:
                differ(name, mine[name][0], data[name][i])
            rows = np.flatnonzero(others["moment"] == i)
            who = [str(snapshot.ids[k]) for k in about["alternatives"]]
            assert who == others["pitcher_id"][rows].tolist(), (game, seq, who, others["pitcher_id"][rows])
            for name in ("pitcher", "pitcher_left", "usual_batters"):
                differ(f"other {name}", theirs[name], others[name][rows])
            moments += 1
            if moments % 3:
                continue
            scored += 1
            r = score(s, snapshot, model, trained)
            differ("PC Score, points", np.nan if r["pc_score"] is None else r["pc_score"], 100 * batch["pc_score"][i])
            assert r["allowed"] == batch["allowed"][i]
            if len(rows):
                best = who[int(np.argmax(batch["each_net"][rows]))]
                same_best += r["alternatives"][0]["name"] == snapshot.data["player_name"][snapshot.find(best)]
            else:
                same_best += 1
    print(f"{date}: {moments:,} moments so far", flush=True)
print(f"same best alternative: {same_best:,} of {scored:,}; largest difference:")
for name, value in worst.items():
    print(f"  {name:28}{value:.2g}")
