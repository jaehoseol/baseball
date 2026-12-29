"""The prepared data of one day: made once from the warehouse, then read from a file."""

from __future__ import annotations

import datetime as dt
import difflib
import os
import unicodedata
from pathlib import Path

import numpy as np

from baseball.features import WinTable, create_snapshot, prior_pa, run_transitions, shrink, win_tables
from baseball.warehouse import build_id, connect

TABLE_SEASONS = 10  # up to the last one the model has seen
RECENT = 1  # a name is first looked for among those who played in the last season or the one before


def prepare(warehouse: Path, date: dt.date, trained: int, directory: Path) -> Path:
    """The file for this day, warehouse and model; made if it does not exist."""
    build = build_id(warehouse)
    path = Path(directory) / f"{date}-{trained}-{build}.npz"
    if not path.exists():
        con = connect(warehouse)
        transitions = run_transitions(con, trained - TABLE_SEASONS + 1, trained)
        ordinary, with_runner = win_tables(con, trained - TABLE_SEASONS + 1, trained)
        data = create_snapshot(con, date)
        con.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.stem}.{os.getpid()}.part.npz")
        tables = {"transitions": transitions, "runs": ordinary.ordinary, "runs_with_runner": with_runner.extra}
        np.savez_compressed(partial, build=np.array(build), **tables, **data)
        partial.replace(path)
    return path


def _plain(name: str) -> str:
    letters = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(letters.replace(".", " ").replace("-", " ").lower().split())


class Snapshot:
    def __init__(self, data: dict[str, np.ndarray]):
        self.data = data
        self.date, self.last_game = (dt.date.fromisoformat(str(data[k])) for k in ("date", "last_game"))
        self.ids = data["player_id"]
        self._names: dict[str, list[int]] = {}
        for i, name in enumerate(data["player_name"]):
            self._names.setdefault(_plain(name), []).append(i)

    @classmethod
    def read(cls, path: Path) -> Snapshot:
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def tables(self) -> tuple[WinTable, WinTable]:
        usual = self.data["runs"]
        return WinTable(usual, usual), WinTable(usual, self.data["runs_with_runner"])

    def describe(self, i: int) -> str:
        d = self.data
        last = f"{d['player_team'][i]}, 마지막 시즌 {d['player_season'][i]}" if d["player_season"][i] else "출전 기록 없음"
        return f"{d['player_name'][i]} ({d['player_id'][i]}, {last})"

    def find(self, who: str) -> int:
        """The row of a player by id or name; -1 for ``?R``, ``?L`` and ``?B``."""
        if who in ("?R", "?L", "?B"):
            return -1
        i = int(np.searchsorted(self.ids, who))
        if i < len(self.ids) and self.ids[i] == who:
            return i
        found = self._names.get(_plain(who), [])
        seasons = self.data["player_season"]
        recent = [i for i in found if seasons[i] >= seasons.max() - RECENT]
        found = recent or found
        if len(found) == 1:
            return found[0]
        if found:
            raise ValueError(f"'{who}' 이름의 선수가 여럿입니다. ID 로 적어 주세요: " + "; ".join(map(self.describe, found)))
        near = [i for name in difflib.get_close_matches(_plain(who), self._names, 5, 0.75) for i in self._names[name]]
        hint = " 비슷한 이름: " + "; ".join(map(self.describe, near[:5])) if near else ""
        raise ValueError(f"'{who}' 선수를 찾을 수 없습니다.{hint} 기록이 없는 선수는 ?R, ?L, ?B 로 적습니다.")

    def team_league(self, team: str) -> str:
        at = np.flatnonzero(self.data["team"] == team)
        if not len(at):
            raise ValueError(f"'{team}' 팀을 찾을 수 없습니다. 있는 팀: {', '.join(self.data['team'])}")
        return str(self.data["team_league"][at[0]])

    def record(self, kind: str, rows: list[int], league: str) -> np.ndarray:
        """FEATURES before the day; players without a record are the league average."""
        counts = np.array([self.data[f"player_{kind}"][i] if i >= 0 else np.zeros(self.data[f"player_{kind}"].shape[1]) for i in rows])
        mean = self.data["league_mean"][self.data["league"] == league]
        return shrink(counts, np.repeat(mean, len(rows), 0), prior_pa(kind)).astype("float32")

    def usual_batters(self, i: int, started: bool) -> float:
        value = self.data["player_starts" if started else "player_relieves"][i] if i >= 0 else np.nan
        return float(self.data["usual_role"][int(started)] if np.isnan(value) else value)

    def bullpen(self, team: str, league: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Rows of the pitchers, how many batters each faces and how likely each is to be fit to pitch."""
        d = self.data
        mine = (d["bullpen_team"] == team) & (d["bullpen_league"] == league)
        return np.searchsorted(self.ids, d["bullpen_pitcher"][mine]), d["bullpen_batters"][mine], d["bullpen_available"][mine]
