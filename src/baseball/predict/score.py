"""From a situation to PC Score with all its parts."""

from __future__ import annotations

import numpy as np

from baseball.features import FEATURES, MATCHUP, PA_OUTCOMES
from baseball.features.bullpen import DAYS
from baseball.model.matchup import Matchup
from baseball.model.pc_score import REAL_SHARE, pc_score
from baseball.predict.situation import Situation
from baseball.predict.snapshot import Snapshot
from baseball.warehouse import RULES

FIT = 0.5  # relievers less likely than this to be fit to pitch are left out (ADR 0033)


def _hand(snapshot: Snapshot, row: int, who: str, kind: str) -> str:
    return who[1:] if row < 0 else str(snapshot.data[f"player_{kind}"][row])


def _is(hand: str, side: str) -> float:
    return np.nan if hand == "" else float(hand == side)


def model_inputs(s: Situation, snapshot: Snapshot) -> tuple[dict, dict, dict]:
    """The arrays that ``load_innings`` and ``load_alternatives`` give for a past moment, and what a reader has to know."""
    if s.date != snapshot.date:
        raise ValueError(f"the situation is of {s.date}, the prepared data of {snapshot.date}")
    snapshot.team_league(s.visitor)
    league = snapshot.team_league(s.home)  # the rules and averages are those of the home team's league
    rested = []
    batters = [snapshot.find(b) for b in s.lineup]
    pitcher = snapshot.find(s.pitcher)
    known = [b for b in batters if b >= 0]
    if len(set(known)) < len(known):
        raise ValueError("lineup: 같은 선수가 두 번 있습니다")
    if pitcher < 0 and s.pitcher == "?B":
        raise ValueError("pitcher: 투수는 ?R 또는 ?L 로 적습니다")

    who, faces, fit = snapshot.bullpen(s.fielding, league)
    if s.available is None:
        gone = {snapshot.find(p) for p in s.already_out} | {pitcher}
        left = [(i, n, f) for i, n, f in zip(who, faces, fit) if i not in gone]
        chosen = [(int(i), float(n)) for i, n, f in left if f >= FIT]
        rested = [int(i) for i, _, f in left if f < FIT]
    else:
        usual = dict(zip(who.tolist(), faces.tolist()))
        rows = [snapshot.find(p) for p in s.available]
        if pitcher >= 0 and pitcher in rows:
            raise ValueError("available: 현재 투수가 들어 있습니다")
        chosen = [(i, usual[i] if i in usual else snapshot.usual_batters(i, False)) for i in rows]
    names = s.available if s.available is not None else [""] * len(chosen)
    hands = [_hand(snapshot, i, n, "throws") for (i, _), n in zip(chosen, names)]

    order = np.roll(np.arange(9), 1 - s.slot)
    state = s.outs * 8 + sum(1 << (b - 1) for b in s.runners)
    situation = {
        "pitcher_left": _is(_hand(snapshot, pitcher, s.pitcher, "throws"), "L"), "batter_left": 0, "batter_switch": 0,
        "outs": s.outs, "on_1b": 1 in s.runners, "on_2b": 2 in s.runners, "on_3b": 3 in s.runners, "inning": s.inning,
        "lead": s.lead, "batters_faced": s.pitcher_batters_faced, "runs_allowed": s.pitcher_runs_allowed,
        "bats_at_home": s.half == "bottom",
    }  # fmt: skip
    rules = dict(zip(RULES, snapshot.data["league_rule"][snapshot.data["league"] == league][0])) | (s.rules or {})
    if s.moment == "inning_start" and s.pitcher_batters_faced:  # he has finished an inning, so he may leave
        rules["three_batter_minimum"] = False
    sides = [_hand(snapshot, i, n, "bats") for i, n in zip(batters, s.lineup)]
    innings = {
        "pitcher": snapshot.record("pitcher", [pitcher], league),
        "batters": snapshot.record("batter", batters, league)[order][None],
        "hands": np.array([[_is(h, "L"), _is(h, "B")] for h in sides], dtype="float32")[order][None],
        "league": snapshot.data["league_mean"][snapshot.data["league"] == league][:, : len(PA_OUTCOMES)].astype("float32"),
        "matchup": np.array([[situation[m] for m in MATCHUP]], dtype="float32"),
        "state": np.array([state]),
        "inning_over": np.array([s.moment == "before_own_batting"]),
        "usual_batters": np.array([snapshot.usual_batters(pitcher, s.pitcher_started)], dtype="float32"),
        "started": np.array([s.pitcher_started]),
    } | {name: np.array([bool(on)]) for name, on in rules.items()}
    others = {
        "moment": np.zeros(len(chosen), dtype=int),
        "pitcher": snapshot.record("pitcher", [i for i, _ in chosen], league) if chosen else np.zeros((0, len(FEATURES)), "float32"),
        "pitcher_left": np.array([_is(h, "L") for h in hands], dtype="float32"),
        "usual_batters": np.array([n for _, n in chosen], dtype="float32"),
    }
    about = {
        "pitcher": pitcher, "batters": batters, "alternatives": [i for i, _ in chosen], "names": names,
        "need_rest": rested, "league": league, "rules": [n for n in RULES if rules[n]],
    }  # fmt: skip
    return innings, others, about


def score(s: Situation, snapshot: Snapshot, model: Matchup, trained: int) -> dict:
    """PC Score and its parts in percentage points, already multiplied by REAL_SHARE, so that they add up."""
    innings, others, about = model_inputs(s, snapshot)

    def label(i, text):
        return text if i < 0 else str(snapshot.data["player_name"][i])

    warnings = []
    averaged = [label(i, n) for i, n in zip(about["batters"], s.lineup) if i < 0 or not snapshot.data["player_batter"][i, 0]]
    pitchers = [(about["pitcher"], s.pitcher), *zip(about["alternatives"], about["names"])]
    averaged += [label(i, n) for i, n in pitchers if i < 0 or not snapshot.data["player_pitcher"][i, 0]]
    if averaged:
        warnings.append(f"기록이 없어 리그 평균으로 본 선수: {', '.join(averaged)}")
    rows = {i for i in (*about["batters"], *(i for i, _ in pitchers)) if i >= 0}
    if old := [i for i in sorted(rows) if 0 < snapshot.data["player_season"][i] < s.date.year - 1]:  # perhaps a namesake
        warnings.append("한 시즌 넘게 출전하지 않은 선수입니다. 맞는지 보세요: " + "; ".join(map(snapshot.describe, old)))
    if (s.date - snapshot.last_game).days > DAYS:
        warnings.append(f"마지막 경기 기록이 {snapshot.last_game} 입니다. 그 뒤의 성적과 등판은 반영되지 않았습니다")
    if trained >= s.date.year and str(snapshot.data["newest_game"]) >= str(s.date):
        warnings.append(f"모델이 {trained}년까지 학습해 이 경기를 이미 보았을 수 있습니다")
    if not about["alternatives"]:
        warnings.append("바꿀 투수가 없습니다. available 에 적어 주세요")
    result = {
        "pc_score": None, "allowed": None, "current": None, "alternatives": [], "manager": None,
        "need_rest": [label(i, "") for i in about["need_rest"]], "rules": about["rules"], "warnings": warnings,
        "versions": {"model": trained, "date": str(snapshot.date), "last_game": str(snapshot.last_game), "warehouse": str(snapshot.data["build"])},
    }  # fmt: skip
    r = pc_score(model, snapshot.data["transitions"], snapshot.tables(), innings, others)
    share = 100 * REAL_SHARE
    result["allowed"] = bool(r["allowed"][0])
    result["current"] = {"name": label(about["pitcher"], s.pitcher), "runs": float(r["runs"][0]), "win": 100 * float(r["win"][0])}
    if about["alternatives"]:
        result["alternatives"] = [
            {
                "name": label(about["alternatives"][k], about["names"][k]),
                "runs": float(r["each_runs"][k]),
                "win": 100 * float(r["each_win"][k]),
                "now": share * float(r["each_win"][k] - r["win"][0]),
                "later": 0.0 - share * float(r["each_cost"][k]),
                "next_days": 0.0 - share * float(r["each_tomorrow"][k]),
                "total": 100 * float(r["each_net"][k]),
            }
            for k in np.argsort(-r["each_net"], kind="stable")
        ]
        if result["allowed"]:
            result["pc_score"] = 100 * float(r["pc_score"][0])
    return result
