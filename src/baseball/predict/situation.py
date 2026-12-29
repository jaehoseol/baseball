"""The situation as a person writes it down: a TOML file, see docs/templates/situation."""

from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from baseball.warehouse import RULES

MOMENTS = ("mid_inning", "inning_start", "before_own_batting")


@dataclass(frozen=True)
class Situation:
    """Players are names or ids, or ``?R``, ``?L``, ``?B`` for somebody without a record, by his hand.

    ``moment``: ``mid_inning`` after a plate appearance; ``inning_start`` before the first batter of the half-inning;
    ``before_own_batting`` when the pitcher has finished an inning and his own team bats first. ``inning`` is then the
    one in which he would be back. ``slot`` is the place in the lineup of whoever is due up.
    """

    date: dt.date
    visitor: str
    home: str
    inning: int
    half: str
    score_visitor: int
    score_home: int
    lineup: tuple[str, ...]
    slot: int
    pitcher: str
    pitcher_started: bool
    pitcher_batters_faced: int
    pitcher_runs_allowed: int
    outs: int = 0
    runners: tuple[int, ...] = ()
    moment: str = "mid_inning"
    available: tuple[str, ...] | None = None
    already_out: tuple[str, ...] = ()
    rules: dict[str, bool] | None = None

    def __post_init__(self):
        def check(right, text):
            if not right:
                raise ValueError(text)

        for f in ("inning", "slot", "outs", "score_visitor", "score_home", "pitcher_batters_faced", "pitcher_runs_allowed"):
            value = getattr(self, f)
            check(isinstance(value, int) and not isinstance(value, bool) and value >= 0, f"{f}: 0 이상의 정수여야 합니다")
        check(isinstance(self.date, dt.date) and not isinstance(self.date, dt.datetime), "date: 2026-09-27 처럼 따옴표 없이 적습니다")
        check(isinstance(self.pitcher_started, bool), "pitcher_started: true 또는 false")
        check(self.half in ("top", "bottom"), "half: top(초) 또는 bottom(말)")
        check(self.moment in MOMENTS, f"moment: {', '.join(MOMENTS)} 중 하나")
        check(self.inning >= 1, "inning: 1 이상")
        check(self.outs <= 2, "outs: 0, 1, 2 중 하나")
        check(set(self.runners) <= {1, 2, 3} and len(set(self.runners)) == len(self.runners), "runners: 1, 2, 3 가운데 주자가 있는 루")
        check(len(self.lineup) == 9, f"lineup: 1번부터 9번까지 9명이어야 합니다 (지금 {len(self.lineup)}명)")
        check(1 <= self.slot <= 9, "slot: 다음 타자의 타순, 1~9")
        check(self.moment == "mid_inning" or self.outs == 0, f"moment 가 {self.moment} 이면 outs 는 0")
        check(self.visitor != self.home, "visitor 와 home 이 같습니다")
        ahead = self.score_home > self.score_visitor
        check(
            self.moment == "before_own_batting" or self.inning < 9 or self.half == "top" or not ahead,
            "9회 이후 말에 홈 팀이 앞서면 경기가 끝난 상황입니다",
        )
        unknown = set(self.rules or ()) - set(RULES)
        check(not unknown, f"rules: 모르는 규칙 {sorted(unknown)}; 있는 것은 {', '.join(RULES)}")
        check(all(isinstance(v, bool) for v in (self.rules or {}).values()), "rules: true 또는 false")

    @property
    def fielding(self) -> str:
        return self.home if self.half == "top" else self.visitor

    @property
    def lead(self) -> int:
        """Of the team in the field."""
        lead = self.score_home - self.score_visitor
        return lead if self.half == "top" else -lead


def read_situation(path: Path) -> Situation:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    names = {f.name for f in fields(Situation)}
    if unknown := set(data) - names:
        raise ValueError(f"모르는 항목: {', '.join(sorted(unknown))}")
    needed = [f.name for f in fields(Situation)][:13]
    if missing := [n for n in needed if n not in data]:
        raise ValueError(f"빠진 항목: {', '.join(missing)}")
    return Situation(**{k: tuple(v) if isinstance(v, list) else v for k, v in data.items()})
