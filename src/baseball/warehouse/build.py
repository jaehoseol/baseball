"""Builds the Parquet tables from event files, one season at a time.

Input:  <events>/<year>/*.EV?  (canonical, never modified)
        <events>/leagues.json  written by the source: event file extension -> league name
        <events>/rules.json    optional, written by the source: league -> rule -> [first season, last season or null]
Output: <root>/<table>/season=<year>/data.parquet and <root>/_meta/<year>.json

A season is skipped when its input files, the code that produces the rows and
the schema version are unchanged.
"""

from __future__ import annotations

import csv
import hashlib
import json
import multiprocessing
import os
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

import baseball.retro
from baseball.retro import EventFile
from baseball.warehouse.extract import extract
from baseball.warehouse.schema import RULES, SCHEMA_VERSION, SEASON_TABLES

# table -> file in Retrosheet's biodata.zip; columns are kept as published, as text
MASTER_FILES = {"person": "biofile0.csv", "team": "teams0.csv", "park": "ballparks0.csv"}


def event_files(season_dir: Path) -> list[Path]:
    return sorted(p for p in season_dir.iterdir() if p.suffix.upper().startswith(".EV"))


def _code_hash() -> str:
    """Hash of the modules that decide what the rows contain."""
    h = hashlib.sha256()
    for package in (Path(baseball.retro.__file__).parent, Path(__file__).parent):
        for path in sorted(package.glob("*.py")):
            h.update(path.name.encode() + path.read_bytes())
    return h.hexdigest()


def _leagues(season_dir: Path) -> dict[str, str]:
    path = season_dir.parent / "leagues.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: the source of the event files has to name their leagues")
    return json.loads(path.read_text(encoding="utf-8"))


def _rules(season_dir: Path) -> list[tuple[str, str]]:
    """(league, rule) for every rule in force in this season."""
    path = season_dir.parent / "rules.json"
    leagues = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if unknown := {rule for rules in leagues.values() for rule in rules} - set(RULES):
        raise ValueError(f"{path} has unknown rules: {sorted(unknown)}")
    season = int(season_dir.name)
    return sorted(
        (league, rule)
        for league, rules in leagues.items()
        for rule, (first, last) in rules.items()
        if first <= season and (last is None or season <= last)
    )


def _fingerprint(paths: list[Path], leagues: dict[str, str], rules: list[tuple[str, str]]) -> dict:
    return {
        "leagues": leagues,
        "rules": [list(r) for r in rules],
        "schema_version": SCHEMA_VERSION,
        "code": _code_hash(),
        "inputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    }


def _write(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)


def build_season(season_dir: Path, root: Path) -> dict:
    """Build one season; returns its meta with ``skipped`` telling whether anything was done."""
    season = season_dir.name
    paths = event_files(season_dir)
    if not paths:
        raise FileNotFoundError(f"no event files in {season_dir}")
    meta_path = root / "_meta" / f"{season}.json"
    leagues = _leagues(season_dir)
    if unknown := {p.suffix.upper() for p in paths} - set(leagues):
        raise ValueError(f"leagues.json does not name the league of {sorted(unknown)} in {season_dir}")
    rules = _rules(season_dir)
    fingerprint = _fingerprint(paths, leagues, rules)
    if meta_path.exists():
        old = json.loads(meta_path.read_text())
        if old["fingerprint"] == fingerprint:
            return {**old, "skipped": True}
        meta_path.unlink()  # an interrupted rebuild must not look finished

    rows: dict[str, list[tuple]] = {name: [] for name in SEASON_TABLES}
    rows["league_rule"].extend(rules)
    for path in paths:
        for game in EventFile.read(path).games:
            for name, new in extract(game, path.name, leagues[path.suffix.upper()]).items():
                rows[name].extend(new)
    for name, schema in SEASON_TABLES.items():
        columns = list(zip(*rows[name])) or [[] for _ in schema]
        arrays = [pa.array(col, type=f.type) for col, f in zip(columns, schema, strict=True)]
        _write(pa.Table.from_arrays(arrays, schema=schema), root / name / f"season={season}" / "data.parquet")

    meta = {"season": int(season), "fingerprint": fingerprint, "rows": {k: len(v) for k, v in rows.items()}}
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=1))
    return {**meta, "skipped": False}


def build_masters(bio_dir: Path, root: Path) -> None:
    for name, filename in MASTER_FILES.items():
        with open(bio_dir / filename, encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            records = list(reader)
        columns = {c: pa.array([r[c] or None for r in records], pa.string()) for c in reader.fieldnames}
        _write(pa.table(columns), root / name / "data.parquet")


def build(events: Path, root: Path, seasons: Iterable[int] | None = None, jobs: int | None = None) -> list[dict]:
    wanted = {str(s) for s in seasons} if seasons is not None else None
    dirs = sorted(d for d in events.iterdir() if d.name.isdigit() and (wanted is None or d.name in wanted))
    if wanted is not None and (missing := wanted - {d.name for d in dirs}):
        raise FileNotFoundError(f"no event files for seasons {sorted(missing)} in {events}")
    # spawn: forking a process that has DuckDB or Arrow threads can deadlock
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=jobs, mp_context=context) as pool:
        return list(pool.map(build_season, dirs, [root] * len(dirs)))
