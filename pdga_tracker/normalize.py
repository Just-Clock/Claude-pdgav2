"""Date and text normalization.

PDGA renders upcoming-event dates in a few shapes:

    "Thu, Jul 30, 2026"              single day
    "August 26-30, 2026"             same-month range
    "July 30 - August 2, 2026"       cross-month range
    "December 30, 2026 - January 2, 2027"   cross-year range

`parse_date_range` returns (start_date, end_date). end_date is None for a
single day. Anything unparseable returns (None, None) rather than raising, so a
single odd row never takes down a whole player's fetch.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional, Tuple

from dateutil import parser as _duparser

_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _month_num(text: str) -> Optional[int]:
    m = re.search(r"[A-Za-z]{3,}", text or "")
    if not m:
        return None
    return _MONTHS.get(m.group(0)[:3].lower())


def _day_num(text: str) -> Optional[int]:
    """First 1- or 2-digit day-of-month number, ignoring any 4-digit year."""
    for token in re.findall(r"\d{1,4}", text or ""):
        if len(token) <= 2:
            day = int(token)
            if 1 <= day <= 31:
                return day
    return None


def _safe_date(year: Optional[int], month: Optional[int], day: Optional[int]):
    if not (year and month and day):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_single(
    text: str,
    default_year: Optional[int] = None,
    default_month: Optional[int] = None,
) -> Optional[date]:
    text = (text or "").strip().strip(",").strip()
    if not text:
        return None
    default = datetime(default_year or 1900, default_month or 1, 1)
    try:
        return _duparser.parse(text, default=default, fuzzy=True).date()
    except (ValueError, OverflowError, TypeError):
        return None


def parse_date_range(text: str) -> Tuple[Optional[date], Optional[date]]:
    """Parse a PDGA date string into (start_date, end_date)."""
    if not text or not text.strip():
        return (None, None)

    # Normalize en/em dashes to a plain hyphen.
    t = re.sub(r"[‒–—―]", "-", text).strip()

    if "-" not in t:
        d = _parse_single(t)
        return (d, None)

    left, right = (p.strip() for p in t.split("-", 1))
    years = _YEAR_RE.findall(t)
    year = int(years[-1]) if years else None

    left_month, right_month = _month_num(left), _month_num(right)
    start_month = left_month or right_month
    end_month = right_month or left_month

    # Explicit month/day/year construction is deterministic for PDGA's formats,
    # including the awkward same-month case where the right side is just a bare
    # day + year ("30, 2026"). Fall back to fuzzy parsing only if that fails.
    start = _safe_date(year, start_month, _day_num(left))
    end = _safe_date(year, end_month, _day_num(right))
    if start is None:
        start = _parse_single(left, default_year=year, default_month=start_month)
    if end is None:
        end = _parse_single(right, default_year=year, default_month=end_month)

    # Cross-year range with a year only on the right ("Dec 30 - Jan 2, 2027"):
    # start would inherit the later year and land after end — roll it back.
    if start and end and start > end:
        try:
            start = start.replace(year=start.year - 1)
        except ValueError:  # Feb 29 edge case
            start = start.replace(year=start.year - 1, day=28)

    return (start, end)


def clean_text(text: str) -> str:
    """Collapse whitespace in scraped text."""
    return re.sub(r"\s+", " ", (text or "")).strip()
