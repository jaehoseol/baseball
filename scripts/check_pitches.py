"""Does the number of pitches thrown tell more than the number of batters faced (ADR 0036)? About a minute per 5-10 seasons.

    python scripts/check_pitches.py WAREHOUSE MODELS FIRST_SEASON LAST_SEASON

What the matchup model misses, in thousandths of a run per plate appearance (positive = more runs than predicted),
by the pitches the pitcher had thrown before, compared with others who had faced as many batters.
"""

import json
import sys
from pathlib import Path

import numpy as np

from baseball.features import MATCHUP, create_matchups, load_matchups
from baseball.features.player_record import PITCHES
from baseball.learn.matchup import load_matchup_model, predict
from baseball.warehouse import connect

RUNS = np.array([-0.27, 0.32, 0.34, 0.47, 0.78, 1.05, 1.40, -0.25])  # usual run values of PA_OUTCOMES

models, first, last = Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
trained = json.loads((models / "matchup" / "meta.json").read_text())["last_season"]
if trained >= first:
    raise SystemExit(f"the model has seen seasons up to {trained}")
con = connect(sys.argv[1])
create_matchups(con)
data = load_matchups(con, first, last)
con.execute(
    f"""create temp table thrown as
        with e as (
          select season, game_id, batting_team, event_seq, pitcher_id, is_pa, {PITCHES} as n,
            pitcher_id = first_value(pitcher_id) over (partition by season, game_id, batting_team order by event_seq) as starter
          from event where season between {first} and {last}
        )
        select season, game_id, event_seq, starter,
          case when count(*) filter (is_pa and n is null) over before = 0 then coalesce(sum(n) filter (is_pa) over before, 0) end as pitches
        from e window before as (partition by season, game_id, batting_team, pitcher_id order by event_seq
          rows between unbounded preceding and 1 preceding)"""
)
# the same rows in the same order as load_matchups
rows = con.execute(
    """select m.game_id, m.pitcher_id, starter, pitches from matchup m
       join league_rate using (season, league)
       join pitcher_asof p on p.season = m.season and p.game_id = m.game_id and p.person_id = pitcher_id
       join batter_asof b on b.season = m.season and b.game_id = m.game_id and b.person_id = batter_id
       join thrown t on t.season = m.season and t.game_id = m.game_id and t.event_seq = m.event_seq
       where m.season between ? and ? order by m.season, m.game_id, m.event_seq""",
    [first, last],
).fetchnumpy()
assert len(rows["starter"]) == len(data["outcome"])
pitches = np.ma.filled(rows["pitches"].astype(float), np.nan)
appearance = np.unique(np.char.add(rows["game_id"].astype(str), rows["pitcher_id"].astype(str)), return_inverse=True)[1]
missed = 1000 * (RUNS[data["outcome"]] - predict(load_matchup_model(models / "matchup"), data).exp().numpy() @ RUNS)
faced = data["matchup"][:, MATCHUP.index("batters_faced")]
starter, known = rows["starter"].astype(bool), ~np.isnan(pitches)
print(f"{first}-{last}, trained up to {trained}: {len(missed):,} plate appearances, pitches known in {100 * known.mean():.1f}%")

print("\nper 10 pitches more than others after as many batters")
for name, rows_of, low, high in (("starter", starter, 3, 30), ("reliever", ~starter, 1, 12)):
    w = known & rows_of & (faced >= low) & (faced < high)
    group, n = np.unique(faced[w], return_inverse=True)[1], np.unique(appearance[w], return_inverse=True)[1]
    x, y = (a - (np.bincount(group, a) / np.bincount(group))[group] for a in (pitches[w] / 10, missed[w]))
    slope = (x * y).sum() / (x * x).sum()
    error = 1.96 * np.sqrt((np.bincount(n, x * (y - slope * x)) ** 2).sum()) / (x * x).sum()
    print(f"  {name:8} {slope:+.2f} (±{error:.2f})")

print("\nstarters by pitches: all, and facing their 19th to 24th batter")
for low, high in ((0, 15), (15, 30), (30, 45), (45, 60), (60, 75), (75, 90), (90, 100), (100, 110)):
    cells = []
    for w in (starter, starter & (faced >= 18) & (faced < 24)):
        w = w & (pitches >= low) & (pitches < high)
        few = w.sum() < 1000
        cells.append("" if few else f"{w.sum():8,} {missed[w].mean():+6.1f} (±{1.96 * missed[w].std() / w.sum() ** 0.5:.1f})")
    print(f"  {low:3}-{high:3}  " + "   ".join(cells))
