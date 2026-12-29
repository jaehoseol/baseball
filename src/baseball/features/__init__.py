"""Model inputs and labels computed from the warehouse, shared by learning and prediction."""

from baseball.features.asof import create_asof_records, prior_pa, shrink
from baseball.features.bullpen import create_bullpen, create_usual_batters
from baseball.features.innings import END, MAX_RUNS, STATES, load_alternatives, load_innings, run_transitions
from baseball.features.labels import create_pitching_change_label
from baseball.features.manager import MANAGER, create_manager_inputs, load_manager_inputs
from baseball.features.matchup import MATCHUP, PA_OUTCOMES, create_matchups, load_matchups
from baseball.features.player_record import (
    COUNTS,
    FEATURES,
    KINDS,
    create_player_game_records,
    record_features,
    record_noise,
)
from baseball.features.situation import SITUATION, create_pitching_situation
from baseball.features.snapshot import create_snapshot
from baseball.features.usage import create_pitcher_usage
from baseball.features.win import WinTable, win_tables

__all__ = [
    "COUNTS",
    "END",
    "FEATURES",
    "KINDS",
    "MANAGER",
    "MATCHUP",
    "MAX_RUNS",
    "PA_OUTCOMES",
    "SITUATION",
    "STATES",
    "WinTable",
    "create_asof_records",
    "create_bullpen",
    "create_manager_inputs",
    "create_matchups",
    "create_pitcher_usage",
    "create_pitching_change_label",
    "create_pitching_situation",
    "create_snapshot",
    "create_usual_batters",
    "create_player_game_records",
    "load_alternatives",
    "load_innings",
    "load_manager_inputs",
    "load_matchups",
    "prior_pa",
    "record_features",
    "record_noise",
    "run_transitions",
    "shrink",
    "win_tables",
]
