"""Column definitions of the warehouse tables (see docs/spec/schema.md).

Bump SCHEMA_VERSION whenever the columns or the meaning of a value change:
seasons built with another version are rebuilt.
"""

import pyarrow as pa

SCHEMA_VERSION = 4

_ID = [("game_id", pa.string()), ("event_seq", pa.int16())]

# one directory per season: <root>/<table>/season=<year>/data.parquet
SEASON_TABLES: dict[str, pa.Schema] = {
    "game": pa.schema(
        [
            ("game_id", pa.string()),
            ("league", pa.string()),  # as named by the source, see leagues.json
            ("date", pa.date32()),
            ("number", pa.int8()),  # 0 single game, 1/2 double-header
            ("visitor", pa.string()),
            ("home", pa.string()),
            ("park", pa.string()),
            ("use_dh", pa.bool_()),
            ("home_bats_first", pa.bool_()),
            ("score_visitor", pa.int16()),
            ("score_home", pa.int16()),
            ("events", pa.int16()),
            ("pitch_detail", pa.string()),  # pitches / count / none
            ("source_file", pa.string()),
        ]
    ),
    "lineup": pa.schema(
        [
            ("game_id", pa.string()),
            ("entry_seq", pa.int16()),  # order of start/sub records in the file
            ("event_seq", pa.int16()),  # first event the entry is in effect for; 0 for starters
            ("is_start", pa.bool_()),
            ("team", pa.int8()),  # 0 visitor, 1 home
            ("batting_order", pa.int8()),  # 0: pitcher in a DH game
            ("position", pa.int8()),  # 1-9, 10 DH, 11 PH, 12 PR
            ("person_id", pa.string()),
        ]
    ),
    "event": pa.schema(
        [
            *_ID,
            # situation before the event
            ("inning", pa.int8()),
            ("batting_team", pa.int8()),  # 0 visitor, 1 home
            ("outs", pa.int8()),
            ("runner_1b", pa.string()),
            ("runner_2b", pa.string()),
            ("runner_3b", pa.string()),
            ("score_visitor", pa.int16()),
            ("score_home", pa.int16()),
            ("batter_id", pa.string()),
            ("pitcher_id", pa.string()),
            # the event
            ("balls", pa.int8()),  # count when the event happened, null if unknown
            ("strikes", pa.int8()),
            ("pitches", pa.string()),
            ("event_text", pa.string()),
            ("result", pa.string()),  # batter result, null for runner-only events
            ("is_pa", pa.bool_()),  # the plate appearance ended
            ("outs_made", pa.int8()),
            ("runs", pa.int8()),
            ("is_ibb", pa.bool_()),
            ("is_sh", pa.bool_()),
            ("is_sf", pa.bool_()),
            ("is_gdp", pa.bool_()),
            ("sb", pa.int8()),
            ("cs", pa.int8()),
        ]
    ),
    "runner_move": pa.schema(
        [
            *_ID,
            ("person_id", pa.string()),
            ("base_from", pa.string()),  # B 1 2 3
            ("base_to", pa.string()),  # 1 2 3 H, X = out
        ]
    ),
    "pitching_change": pa.schema(
        [
            *_ID,  # event_seq: first event the new pitcher faces
            ("team", pa.int8()),  # fielding team
            ("pitcher_out", pa.string()),
            ("pitcher_in", pa.string()),
            ("balls", pa.int8()),  # count when the change was made, null if unknown
            ("strikes", pa.int8()),
        ]
    ),
    "league_rule": pa.schema([("league", pa.string()), ("rule", pa.string())]),  # the RULES a league played by
    "anomaly": pa.schema([("game_id", pa.string()), ("kind", pa.string()), ("detail", pa.string())]),
}

# Rules that some leagues have in some seasons. A league has none of them unless its source says so in rules.json.
RULES = {
    "automatic_runner": "extra innings start with a runner on second",
    "three_batter_minimum": "a pitcher has to face three batters or finish the inning",
}
