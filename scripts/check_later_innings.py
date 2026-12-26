"""Who covers the innings after the starter? Behind LATER_QUALITY in baseball.learn.pc_score (ADR 0037). About 20 seconds.

    python scripts/check_later_innings.py WAREHOUSE FIRST_SEASON LAST_SEASON

Games in which the starter left within three runs either way. Quality is what a pitcher's record is worth in runs per
inning; positive is worse. It is given as distance from the average of the bullpen (each reliever counted by how many
batters he usually faces) in standard deviations of that bullpen.
"""

import sys

import numpy as np

from baseball.features import create_asof_records, create_bullpen
from baseball.learn.pc_score import LATER_QUALITY
from baseball.warehouse import connect

first, last = int(sys.argv[2]), int(sys.argv[3])
con = connect(sys.argv[1])
create_asof_records(con)
create_bullpen(con)
RUNS = {"k": -0.27, "bb": 0.32, "hbp": 0.34, "single": 0.47, "double": 0.78, "triple": 1.05, "hr": 1.40, "other": -0.25}
quality = "4.3 * (" + " + ".join(f"{v} * x.{k}" for k, v in RUNS.items()) + ")"
con.execute(
    f"""create temp table appearance as
        with e as (
          select *, pitcher_id = first_value(pitcher_id) over (partition by season, game_id, batting_team order by event_seq) as starter,
            case when batting_team = 0 then score_home - score_visitor else score_visitor - score_home end as lead
          from event where season between {first} and {last} and inning <= 9
        )
        select season, game_id, batting_team, pitcher_id, starter, count(*) filter (is_pa) as batters, sum(outs_made) as outs,
          min(event_seq) as entered, arg_min(lead, event_seq) as lead
        from e group by all"""
)
rows = con.execute(
    f"""with relief as (
          select season, game_id, batting_team, sum(batters * {quality}) / sum(batters) as actual, arg_min(lead, entered) as lead
          from appearance a join pitcher_asof x using (season, game_id) where not starter and batters > 0 and x.person_id = a.pitcher_id group by all
        ), pool as (
          select season, game_id, batting_team, count(*) as n, sum(b.batters * {quality}) / sum(b.batters) as mean,
            sqrt(sum(b.batters * ({quality}) ** 2) / sum(b.batters) - (sum(b.batters * {quality}) / sum(b.batters)) ** 2) as sd
          from bullpen b join pitcher_asof x using (season, game_id) where x.person_id = b.pitcher_id and b.available >= 0.5 and b.batters > 0 group by all
        )
        select 9 - s.outs / 3 as need, (actual - mean) / sd as z from relief join pool using (season, game_id, batting_team)
        join appearance s using (season, game_id, batting_team)
        where s.starter and n >= 3 and sd > 0 and abs(relief.lead) <= 3 and s.outs < 27"""
).fetchnumpy()
need, z = (np.asarray(rows[k], dtype=float) for k in ("need", "z"))
z = np.clip(z, -4, 4)
slope, level = np.polyfit(np.log(need), z, 1)
print(f"{first}-{last}: {len(z):,} games; best line: {level:+.3f} {slope:+.3f} x ln(innings); in use: {LATER_QUALITY[0]:+.3f} {LATER_QUALITY[1]:+.3f}")
print("innings to cover: games, quality of those who did, in use")
for low in range(9):
    w = (need > low) & (need <= low + 1)
    if w.sum() >= 30:
        print(f"  {low}-{low + 1}  {w.sum():6,}  {z[w].mean():+.2f} (±{1.96 * z[w].std() / w.sum() ** 0.5:.2f})  {(LATER_QUALITY[0] + LATER_QUALITY[1] * np.log(need[w])).mean():+.2f}")
