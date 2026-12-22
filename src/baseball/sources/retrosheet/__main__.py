"""python -m baseball.sources.retrosheet DATA_DIR FIRST_YEAR LAST_YEAR [--refresh]"""

import argparse
from pathlib import Path

from baseball.sources.retrosheet import fetch


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.sources.retrosheet", description="Download Retrosheet data.")
    ap.add_argument("data", type=Path)
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int)
    ap.add_argument("--refresh", action="store_true", help="download again even if present")
    args = ap.parse_args()
    fetch(args.data, range(args.first, args.last + 1), args.refresh)


if __name__ == "__main__":
    main()
