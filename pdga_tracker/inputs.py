"""Input parsing for the GUI — kept out of app.py so it can be unit-tested.

Accepts whatever the user pastes or uploads: numbers separated by newlines,
commas, spaces, or mixed, with optional '#'-comment lines. Returns the PDGA
numbers as ints, de-duplicated, preserving first-seen order.
"""

from __future__ import annotations

import re
from typing import List

_NUMBER_RE = re.compile(r"\d+")


def parse_player_numbers(text: str) -> List[int]:
    """Extract de-duplicated PDGA numbers from free-form text."""
    seen: set[int] = set()
    out: List[int] = []
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0]  # strip trailing comments
        for token in _NUMBER_RE.findall(line):
            n = int(token)
            if n not in seen:
                seen.add(n)
                out.append(n)
    return out
