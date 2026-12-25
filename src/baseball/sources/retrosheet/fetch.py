"""Downloads Retrosheet data. The files carry the notice quoted in the README.

<data>/raw/retrosheet/     the zip files as published
<data>/events/retrosheet/<year>/   event files, rosters, team list
<data>/events/retrosheet/leagues.json   which league each event file extension stands for
<data>/events/retrosheet/rules.json     which optional rules each league played by, and when
<data>/gamelogs/gl<year>.txt
<data>/bio/                people, teams, parks
"""

from __future__ import annotations

import json
import urllib.request
import zipfile
from collections.abc import Iterable
from pathlib import Path

BASE = "https://www.retrosheet.org"

# American, National, Federal, Negro leagues
LEAGUES = {".EVA": "AL", ".EVN": "NL", ".EVF": "FL", ".EVR": "NGL"}
# regular season; rule -> first and last season, null for no end. The rules are listed in baseball.warehouse.RULES.
_MLB = {"automatic_runner": [2020, None], "three_batter_minimum": [2020, None]}
RULES = {"AL": _MLB, "NL": _MLB}


def _download(url: str, dest: Path, refresh: bool) -> Path:
    if refresh or not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as response:
            tmp.write_bytes(response.read())
        with zipfile.ZipFile(tmp) as z:  # an error page is not a zip
            if z.testzip() is not None:
                raise OSError(f"corrupt download: {url}")
        tmp.replace(dest)
    return dest


def _extract(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)


def fetch(data: Path, years: Iterable[int], refresh: bool = False) -> None:
    """Fetch the given seasons and the master files; existing downloads are reused."""
    raw = data / "raw" / "retrosheet"
    _extract(_download(f"{BASE}/downloads/biodata.zip", raw / "biodata.zip", refresh), data / "bio")
    root = data / "events" / "retrosheet"
    root.mkdir(parents=True, exist_ok=True)
    (root / "leagues.json").write_text(json.dumps(LEAGUES, indent=1) + "\n", encoding="utf-8")
    (root / "rules.json").write_text(json.dumps(RULES, indent=1) + "\n", encoding="utf-8")
    for y in years:
        events = _download(f"{BASE}/events/{y}eve.zip", raw / f"{y}eve.zip", refresh)
        _extract(events, root / str(y))
        _extract(_download(f"{BASE}/gamelogs/gl{y}.zip", raw / f"gl{y}.zip", refresh), data / "gamelogs")
