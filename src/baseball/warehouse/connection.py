"""Read access: an in-memory DuckDB with one view per Parquet table."""

from __future__ import annotations

import hashlib
from pathlib import Path

import duckdb

from baseball.warehouse.build import MASTER_FILES
from baseball.warehouse.schema import SEASON_TABLES


def connect(root: str | Path) -> duckdb.DuckDBPyConnection:
    """Season tables get a ``season`` column from their directory name."""
    root = Path(root).resolve()
    con = duckdb.connect()
    sources = {name: f"{name}/season=*/data.parquet" for name in SEASON_TABLES}
    sources |= {name: f"{name}/data.parquet" for name in MASTER_FILES}
    for name, pattern in sources.items():
        if any(root.glob(pattern)):
            path = f"{root}/{pattern}".replace("'", "''")
            hive = ", hive_partitioning=true" if name in SEASON_TABLES else ""
            con.execute(f"create view {name} as select * from read_parquet('{path}'{hive})")
    return con


def build_id(root: str | Path) -> str:
    """Identifies the exact contents, so that a model can record what it was trained on."""
    h = hashlib.sha256()
    for path in sorted((Path(root) / "_meta").glob("*.json")):
        h.update(path.name.encode() + path.read_bytes())
    return h.hexdigest()[:16]
