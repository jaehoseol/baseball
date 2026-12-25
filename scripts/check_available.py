"""Is ``available`` in the bullpen right? Quoted in docs/spec/ml.md. A few seconds.

    python scripts/check_available.py WAREHOUSE FIRST_SEASON LAST_SEASON
"""

import sys

from baseball.features import create_bullpen
from baseball.warehouse import connect

first, last = int(sys.argv[2]), int(sys.argv[3])
con = connect(sys.argv[1])
create_bullpen(con)
con.execute(
    """create temp table seen as select b.*, l.one, l.two, l.three, l.pitched, avg(l.pitched::int) over (partition by season, pitcher_id) as usual
       from bullpen b join bullpen_load l using (season, game_id, batting_team, pitcher_id) where season between ? and ?""",
    [first, last],
)
fresh = con.execute("select sum(pitched::int) / sum(usual) from seen where one = 0 and two = 0 and three = 1").fetchone()[0]
print(f"{first}-{last}\navailable, as predicted: pitchers, share %, mean, and how it was in these seasons")
for row in con.execute(
    f"""select floor(least(available, 0.999) * 10) / 10 as a, count(*), 100 * count(*) / sum(count(*)) over (), avg(available),
          sum(pitched::int) / sum(usual) / {fresh} from seen where one + two + three > 0 group by 1 order by 1"""
).fetchall():
    print("  {:.1f}  {:8,}  {:5.1f}  {:.2f}  {:.2f}".format(*row))
print("below 0.5: % of the pitchers, % of those who did pitch; pitchers left per game")
print("  {:.1f}  {:.1f}  {:.1f}".format(*con.execute(
    """select 100 * avg((available < 0.5)::int), 100 * sum((available < 0.5 and pitched)::int) / sum(pitched::int),
         sum((available >= 0.5)::int) / count(distinct (season, game_id, batting_team)) from seen"""
).fetchone()))  # fmt: skip
print("the most common workloads below 0.5 (classes of batters yesterday, two and three days ago): pitchers, available, pitched %")
for row in con.execute(
    "select one, two, three, count(*), avg(available), 100 * avg(pitched::int) from seen where available < 0.5 group by all order by 4 desc limit 8"
).fetchall():
    print("  {} {} {}  {:7,}  {:.2f}  {:.1f}".format(*row))
