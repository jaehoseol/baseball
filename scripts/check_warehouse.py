"""Compare the warehouse with the Retrosheet Game Logs, using SQL on the Parquet tables only.

    python scripts/check_warehouse.py WAREHOUSE_ROOT GAMELOG_DIR

This checks what the state engine's own validation cannot: that the rows written to disk
still add up to the published box-score totals.
"""

import sys
from collections import Counter
from pathlib import Path

from baseball.retro.gamelog import read_gamelog
from baseball.warehouse import connect

STATS = ("AB", "H", "2B", "3B", "HR", "SH", "SF", "HBP", "BB", "IBB", "K", "SB", "CS", "GDP", "CI")
QUERY = """
with stats as (
  select game_id, batting_team as team, sum(runs) as runs,
    count(*) filter (is_pa and result not in ('W', 'HP', 'C') and not is_sh and not is_sf),
    count(*) filter (result in ('S', 'D', 'DGR', 'T', 'HR')),
    count(*) filter (result in ('D', 'DGR')), count(*) filter (result = 'T'),
    count(*) filter (result = 'HR'), count(*) filter (is_sh), count(*) filter (is_sf),
    count(*) filter (result = 'HP'), count(*) filter (result = 'W'), count(*) filter (is_ibb),
    count(*) filter (result = 'K'), sum(sb), sum(cs), count(*) filter (is_gdp),
    count(*) filter (result = 'C')
  from event where season = ? group by all)
select * from stats
"""


def main(root: str, gamelogs: str) -> int:
    con = connect(root)
    seasons = [s for (s,) in con.execute("select distinct season from game order by 1").fetchall()]
    differences: Counter = Counter()
    examples: dict[str, str] = {}
    teams = 0
    for season in seasons:
        rows = {r.game_id: r for r in read_gamelog(Path(gamelogs) / f"gl{season}.txt")}
        for game_id, team, runs, *values in con.execute(QUERY, [season]).fetchall():
            row = rows.get(game_id)
            if row is None:
                continue
            teams += 1
            pairs = [("R", runs, row.runs[team])]
            pairs += [(k, v, row.offense[team][k]) for k, v in zip(STATS, values, strict=True)]
            for key, mine, log in pairs:
                if log is not None and mine != log:
                    differences[key] += 1
                    examples.setdefault(key, f"{game_id} team {team}: {mine} != {log}")
    print(f"{len(seasons)} seasons, {teams:,} team-games compared, differences {dict(differences)}")
    for key, text in examples.items():
        print(f"  {key}: {text}")
    return 1 if differences else 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
