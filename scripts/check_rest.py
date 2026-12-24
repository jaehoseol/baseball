"""What does a reliever's work today take away in the next days? Quoted in docs/spec/ml.md.

    python scripts/check_rest.py WAREHOUSE FIRST_SEASON LAST_SEASON

One row per game and pitcher in the bullpen (ADR 0023), May to August: did he pitch, and how much in the four days
before. Quality is runs per inning against the average, from his record before the game and usual run values.
"""

import sys

import numpy as np

from baseball.features import create_asof_records
from baseball.warehouse import connect

BATTERS_PER_INNING = 4.3
RUNS = {"k": -0.27, "bb": 0.31, "hbp": 0.34, "single": 0.45, "double": 0.77, "triple": 1.05, "hr": 1.4}  # others as an out
WIN_POINTS_PER_RUN = 10  # percentage points, at the start of a game (ADR 0025)

first, last = int(sys.argv[2]), int(sys.argv[3])
con = connect(sys.argv[1])
create_asof_records(con)
expected = f"{BATTERS_PER_INNING} * (-0.27 * p.other + " + " + ".join(f"{v} * p.{k}" for k, v in RUNS.items()) + ")"
actual = f"{BATTERS_PER_INNING} * (-0.27 + (" + " + ".join(f"{v + 0.27} * r.{k}" for k, v in RUNS.items()) + ") / r.pa)"
con.execute("create temp table worked as select person_id, date, sum(pa) as pa from pitcher_game_record join game using (season, game_id) group by all")
days = " ".join(f"left join worked d{i} on d{i}.person_id = b.pitcher_id and d{i}.date = g.date - {i}" for i in range(1, 5))
con.execute(
    f"""create temp table panel as
    select b.season, b.game_id, b.batting_team, b.pitcher_id, coalesce(r.pa, 0) as pa, {expected} as quality, {actual} as actual,
      {", ".join(f"coalesce(d{i}.pa, 0) as day{i}" for i in range(1, 5))}
    from bullpen b join game g using (season, game_id)
    join pitcher_asof p on p.season = b.season and p.game_id = b.game_id and p.person_id = b.pitcher_id
    left join pitcher_game_record r on r.season = b.season and r.game_id = b.game_id and r.person_id = b.pitcher_id {days}
    where b.season between {first} and {last} and month(g.date) between 5 and 8"""
)
print(f"{first}-{last}\nbatters faced yesterday: rows, pitched today %, batters today")
for row in con.execute(
    """select case when day1 = 0 then '0' when day1 <= 3 then '1-3' when day1 <= 5 then '4-5' when day1 <= 8 then '6-8' else '9+' end as k,
         count(*), 100 * avg((pa > 0)::int), avg(pa) from panel group by 1 order by 1"""
).fetchall():
    print("  {:4} {:7,}  {:.1f}  {:.2f}".format(*row))

d = con.execute("select season || pitcher_id as who, * from panel").fetchnumpy()
who = np.unique(np.asarray(d["who"]).astype(str), return_inverse=True)[1]
size = np.bincount(who)


def within(x):
    """Against the same pitcher's average in the same season."""
    return x - (np.bincount(who, x) / size)[who]


x = np.column_stack([within(d[f"day{i}"].astype(float)) for i in range(1, 5)])
y = within(d["pa"].astype(float))
b = np.linalg.lstsq(x, y, rcond=None)[0]
score = np.zeros((len(size), 4))
np.add.at(score, who, x * (y - x @ b)[:, None])
inverse = np.linalg.inv(x.T @ x)
error = 1.96 * np.sqrt((inverse @ (score.T @ score) @ inverse).sum())
print("batters today per batter faced 1, 2, 3, 4 days ago:", np.round(b, 3), f"sum {b.sum():.3f} ±{error:.3f}")

print("runs per inning against his own record, when he does pitch")
for rest, runs, spread in con.execute(
    """select case when day1 > 0 and day2 > 0 then 'both days before' when day1 > 0 then 'yesterday' when day2 > 0 then 'two days ago'
         else 'rested' end, sum((actual - quality) * pa) / sum(pa), stddev(actual - quality) / sqrt(count(*)) from panel where pa > 0 group by 1 order by 1"""
).fetchall():
    print(f"  {rest:17} {runs:+.3f} ±{1.96 * spread:.3f}")

print("quarters of the bullpen, best first: runs per inning; cost of 4 batters today if the worst pitcher fills in, win points")
for quarter, quality, worse in con.execute(
    """select q, avg(quality), avg(worst - quality) from (select *, max(quality) over w as worst,
         ntile(4) over (partition by season, game_id, batting_team order by quality) as q
         from panel window w as (partition by season, game_id, batting_team)) group by 1 order by 1"""
).fetchall():
    print(f"  {quarter}  {quality:+.3f}  {-b.sum() * 4 / BATTERS_PER_INNING * worse * WIN_POINTS_PER_RUN:.2f}")
