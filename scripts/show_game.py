"""PC Score through one game, plate appearance by plate appearance.

    python scripts/show_game.py WAREHOUSE MODELS GAME_ID [RULE=on|off ...]

The game is played by the rules of its league and season unless they are turned on or off here,
e.g. three_batter_minimum=off. The names are in baseball.warehouse.RULES.

Each row is the moment after a plate appearance: what has just happened, what the current pitcher and the average
alternative would allow until the end of the inning, and the best three alternatives with what each would gain in
percentage points. The first of them is PC Score. "managers" is how likely managers were to change the pitcher in
such a moment (ADR 0030). "->" marks the changes that were made.
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import (
    MATCHUP, create_manager_inputs, create_matchups, create_pitching_situation, load_alternatives, load_innings,
    load_manager_inputs, run_transitions, win_tables,
)  # fmt: skip
from baseball.learn.manager import load_manager_model, predict
from baseball.learn.matchup import load_matchup_model
from baseball.learn.pc_score import pc_score
from baseball.warehouse import RULES, connect

warehouse, models, game = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
rules = {name: {"on": True, "off": False}[value] for name, value in (a.split("=") for a in sys.argv[4:])}
trained = max(json.loads((models / name / "meta.json").read_text())["last_season"] for name in ("matchup", "manager"))
con = connect(warehouse)
found = con.execute("select season, date, visitor, home, score_visitor, score_home from game where game_id = ?", [game]).fetchone()
if not found:
    raise SystemExit(f"no game {game}")
season, date, visitor, home, runs_visitor, runs_home = found
if trained >= season:
    raise SystemExit(f"the model has seen seasons up to {trained}")
create_matchups(con)
create_pitching_situation(con)
data = load_innings(con, season, season, walk_offs=True, game=game, rules=rules)
others = load_alternatives(con, data)
tables = win_tables(con, trained - 9, trained)
r = pc_score(load_matchup_model(models / "matchup"), run_transitions(con, trained - 9, trained), tables, data, others)
create_manager_inputs(con)
moments = load_manager_inputs(con, season, season, game=game)
managers = dict(zip(moments["event_seq"], predict(load_manager_model(models / "manager"), moments)))
names = dict(con.execute("select id, usename || ' ' || lastname from person").fetchall())
plays = {
    row[0]: row[1:]
    for row in con.execute(
        """select event_seq, inning, batter_id, event_text, outs + outs_made,
             lead(pitcher_id) over (partition by batting_team order by event_seq)
           from event where season = ? and game_id = ? and is_pa""",
        [season, game],
    ).fetchall()
}
print(f"{date} {visitor} {runs_visitor} - {home} {runs_home}   trained up to {trained}   rules: {", ".join(n for n in RULES if data[n].any()) or "none"}")
for side, team in ((0, home), (1, visitor)):
    print(f"\n{team} in the field\ninning outs bases lead  batter: play | runs now, alternatives | win now | managers | PC Score | best alternatives")
    for i in np.flatnonzero(data["batting_team"] == side):
        inning, batter, text, outs, following = plays[data["event_seq"][i]]
        state, lead = int(data["state"][i]), int(data["matchup"][i, MATCHUP.index("lead")])
        bases = "".join(str(b + 1) if state >> b & 1 else "-" for b in range(3))
        mine = np.flatnonzero(others["moment"] == i)
        best = mine[np.argsort(-r["each_net"][mine])][:3]
        score = f"{100 * r['pc_score'][i]:+.1f}" if r["allowed"][i] else "not allowed"
        after = "end" if data["inning_over"][i] else f"{outs} out"
        print(
            f"{inning:2} {after:5} {bases} {lead:+d}  {names[batter]}: {text} | {r['runs'][i]:.2f}, {r['other_runs'][i]:.2f}"
            f" | {100 * r['win'][i]:.0f}% | {100 * managers[data['event_seq'][i]]:.0f}% | {score} | "
            + ", ".join(f"{names[others['pitcher_id'][k]]} {100 * r['each_net'][k]:+.1f}" for k in best)
        )
        if following and following != data["pitcher_id"][i]:
            k = mine[others["pitcher_id"][mine] == following]
            shown = f"{r['each_runs'][k[0]]:.2f}, {100 * r['each_net'][k[0]]:+.1f}" if len(k) else "not in the list"
            print(f"   -> {names[data['pitcher_id'][i]]} out, {names[following]} in ({shown})")
