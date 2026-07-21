"""Local live runner — validates the PDGA pipeline against real profiles.

Run this on your own machine (it makes live requests to pdga.com, which the
build sandbox can't):

    python scripts/run_local.py                 # uses sample_players.txt
    python scripts/run_local.py 27523 75892     # explicit numbers

It fetches each player's upcoming events, aggregates them into one table sorted
soonest-first, and prints the result plus any per-player fetch errors.
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdga_tracker.aggregate import aggregate, build_table, collect_errors
from pdga_tracker.fetch_pdga import PDGAFetcher


def load_numbers(args):
    if args:
        return [int(a) for a in args]
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "sample_players.txt",
    )
    numbers = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if re.fullmatch(r"\d+", line):
                numbers.append(int(line))
    return numbers


def main():
    numbers = load_numbers(sys.argv[1:])
    print(f"Fetching {len(numbers)} players from PDGA (1s between requests)...\n")

    results = PDGAFetcher(delay_seconds=1.0).fetch(numbers)
    tournaments = aggregate(results)
    rows = build_table(tournaments)

    try:
        import pandas as pd

        df = pd.DataFrame(rows, columns=["When", "Date", "Tournament", "Players", "# Players", "URL"])
        with pd.option_context("display.max_rows", None, "display.width", 200):
            print(df.to_string(index=False))
    except ImportError:
        for r in rows:
            print(f'{r["When"]:>12}  {r["Date"]:<22}  {r["Tournament"]}')
            print(f'              players: {r["Players"]}')

    errors = collect_errors(results)
    if errors:
        print(f"\n{len(errors)} player(s) could not be loaded:")
        for e in errors:
            print(f"  #{e.player.number}: {e.error}")


if __name__ == "__main__":
    main()
