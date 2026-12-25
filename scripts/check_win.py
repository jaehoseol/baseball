"""Does the win probability table fit the games? At the start of every half-inning, on seasons after those it is made from.

    python scripts/check_win.py WAREHOUSE TRAINED_LAST FIRST_SEASON LAST_SEASON
"""

import sys

import numpy as np

from baseball.features import win_tables
from baseball.warehouse import connect

trained, first, last = map(int, sys.argv[2:5])
con = connect(sys.argv[1])
ordinary, with_runner = win_tables(con, trained - 9, trained)
rows = con.execute(
    """with half as (select season, game_id, inning, batting_team, sum(runs) as runs from event
         where season between ? and ? group by all)
       select half.season, inning, batting_team, coalesce(sum(case when batting_team = 1 then runs else -runs end) over (
         partition by season, game_id order by inning, batting_team rows between unbounded preceding and 1 preceding), 0) as lead,
         score_home > score_visitor as won, coalesce(rule, '') != '' as runner
       from half join game using (season, game_id)
       left join league_rule r on r.season = half.season and r.league = game.league and rule = 'automatic_runner' where score_home != score_visitor""",
    [first, last],
).fetchnumpy()
runner, inning, side, lead, won = (np.asarray(rows[k]).astype(int) for k in ("runner", "inning", "batting_team", "lead", "won"))
p = np.where(runner == 1, with_runner.at(inning, side, lead), ordinary.at(inning, side, lead))
q = np.clip(p, 1e-4, 1 - 1e-4)
print(f"{first}-{last}: {len(p):,} half-innings, log loss {-np.where(won, np.log(q), np.log(1 - q)).mean():.4f}")
print("tenths, predicted/actual: " + "  ".join(f"{100 * p[t].mean():.1f}/{100 * won[t].mean():.1f}" for t in np.array_split(np.argsort(p), 10)))
for i, s in ((1, 0), (5, 0), (8, 0), (8, 1), (9, 0), (9, 1), (10, 0), (10, 1)):
    cells = []
    for d in (-3, -2, -1, 0, 1, 2, 3):
        m = (inning == i) & (side == s) & (lead == d)
        cells.append(f"{d:+d}: {100 * p[m].mean():.0f}/{100 * won[m].mean():.0f}" if m.sum() >= 100 else f"{d:+d}: -")
    print(f"{'top' if s == 0 else 'bottom':6} {i:2}  " + "  ".join(cells))
