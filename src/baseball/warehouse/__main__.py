"""python -m baseball.warehouse EVENTS_DIR ROOT [--bio DIR] [--seasons 2019 2020 ...] [--jobs N]"""

import argparse
from pathlib import Path

from baseball.warehouse import build, build_id, build_masters


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.warehouse", description="Build the Parquet tables.")
    ap.add_argument("events", type=Path, help="directory with one sub-directory of event files per year")
    ap.add_argument("root", type=Path, help="warehouse directory")
    ap.add_argument("--bio", type=Path, help="directory with the files of biodata.zip")
    ap.add_argument("--seasons", type=int, nargs="+")
    ap.add_argument("--jobs", type=int)
    args = ap.parse_args()
    if args.bio:
        build_masters(args.bio, args.root)
    metas = build(args.events, args.root, args.seasons, args.jobs)
    built = [m for m in metas if not m["skipped"]]
    print(f"seasons: {len(built)} built, {len(metas) - len(built)} unchanged")
    for table in metas[0]["rows"] if metas else ():
        print(f"  {table:16} {sum(m['rows'][table] for m in metas):>12,} rows")
    print("build id", build_id(args.root))


if __name__ == "__main__":
    main()
