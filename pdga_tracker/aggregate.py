"""Aggregation: merge per-player results into one sorted tournament table.

Pipeline:
    aggregate(results, today) ->
        1. flatten every successful player's tournaments
        2. merge duplicates (same event across multiple players) into one row,
           unioning the attendee lists
        3. drop events that have already finished relative to `today`
        4. sort soonest-first (undated events sort to the end)

`build_table` turns the sorted tournaments into display-ready row dicts for the
GUI. Neither function touches the network, so both are fully unit-testable.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from .models import Player, PlayerResult, Tournament

_MONTH_ABBR = [
    "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


# --------------------------------------------------------------------------- #
# Attendee + tournament merging
# --------------------------------------------------------------------------- #
def _merge_attendees(existing: List[Player], new: List[Player]) -> List[Player]:
    """Union two attendee lists by PDGA number, preferring a known name, and
    return them sorted by number for deterministic output."""
    by_number: Dict[int, Player] = {}
    for p in list(existing) + list(new):
        current = by_number.get(p.number)
        if current is None:
            by_number[p.number] = p
        elif not current.name and p.name:
            by_number[p.number] = p  # upgrade to the version that has a name
    return sorted(by_number.values(), key=lambda p: p.number)


def _merge_into(target: Tournament, other: Tournament) -> None:
    """Fold `other` (same event) into `target` in place."""
    target.attendees = _merge_attendees(target.attendees, other.attendees)
    # Prefer whatever richer metadata is available.
    if not target.location and other.location:
        target.location = other.location
    if not target.tier and other.tier:
        target.tier = other.tier
    if target.end_date is None and other.end_date is not None:
        target.end_date = other.end_date
    if target.start_date is None and other.start_date is not None:
        target.start_date = other.start_date
    if not target.raw_date_text and other.raw_date_text:
        target.raw_date_text = other.raw_date_text


def _effective_end(t: Tournament) -> Optional[date]:
    """Last day the event is relevant: its end date, or its start date."""
    return t.end_date or t.start_date


def merge_tournaments(tournaments: List[Tournament]) -> List[Tournament]:
    """Collapse duplicate events (by dedup_key) into single rows."""
    merged: Dict[str, Tournament] = {}
    for t in tournaments:
        key = t.dedup_key()
        if key in merged:
            _merge_into(merged[key], t)
        else:
            # Copy so we never mutate the caller's objects while merging.
            merged[key] = Tournament(
                name=t.name,
                start_date=t.start_date,
                end_date=t.end_date,
                location=t.location,
                tier=t.tier,
                source=t.source,
                event_url=t.event_url,
                attendees=list(t.attendees),
                raw_date_text=t.raw_date_text,
            )
    return list(merged.values())


def sort_tournaments(tournaments: List[Tournament]) -> List[Tournament]:
    """Soonest-first by start date; undated events last; name as tie-break."""
    return sorted(
        tournaments,
        key=lambda t: (
            t.start_date is None,
            t.start_date or date.max,
            t.name.lower(),
        ),
    )


def aggregate(
    results: List[PlayerResult],
    today: Optional[date] = None,
    drop_finished: bool = True,
) -> List[Tournament]:
    """Full aggregation from raw per-player results to a sorted table."""
    if today is None:
        today = date.today()

    flat: List[Tournament] = []
    for r in results:
        if r.ok:
            flat.extend(r.tournaments)

    merged = merge_tournaments(flat)

    if drop_finished:
        kept = []
        for t in merged:
            end = _effective_end(t)
            # Keep undated events (can't judge) and anything not yet finished.
            if end is None or end >= today:
                kept.append(t)
        merged = kept

    return sort_tournaments(merged)


def collect_errors(results: List[PlayerResult]) -> List[PlayerResult]:
    """Player fetches that failed, for surfacing in the UI."""
    return [r for r in results if not r.ok]


# --------------------------------------------------------------------------- #
# Display formatting
# --------------------------------------------------------------------------- #
def format_date_range(start: Optional[date], end: Optional[date]) -> str:
    """Human-readable date or range, e.g.:

        'Aug 7, 2026'
        'Aug 26–30, 2026'          (same month)
        'Jul 30 – Aug 2, 2026'     (same year)
        'Dec 30, 2026 – Jan 2, 2027'
    """
    if start is None:
        return "Date TBD"
    sm = _MONTH_ABBR[start.month]
    if end is None or end == start:
        return f"{sm} {start.day}, {start.year}"
    em = _MONTH_ABBR[end.month]
    if start.year == end.year and start.month == end.month:
        return f"{sm} {start.day}–{end.day}, {start.year}"
    if start.year == end.year:
        return f"{sm} {start.day} – {em} {end.day}, {start.year}"
    return f"{sm} {start.day}, {start.year} – {em} {end.day}, {end.year}"


def days_until(start: Optional[date], today: Optional[date] = None) -> Optional[int]:
    """Whole days from `today` until the event start (negative if already begun)."""
    if start is None:
        return None
    if today is None:
        today = date.today()
    return (start - today).days


def _countdown_label(t: Tournament, today: date) -> str:
    start = t.start_date
    if start is None:
        return ""
    d = (start - today).days
    if d < 0:
        return "ongoing"
    if d == 0:
        return "today"
    if d == 1:
        return "tomorrow"
    return f"in {d} days"


def build_table(
    tournaments: List[Tournament], today: Optional[date] = None
) -> List[Dict[str, str]]:
    """Turn sorted tournaments into display-ready row dicts for the GUI."""
    if today is None:
        today = date.today()
    rows: List[Dict[str, str]] = []
    for t in tournaments:
        rows.append(
            {
                "Date": format_date_range(t.start_date, t.end_date),
                "When": _countdown_label(t, today),
                "Tournament": t.name,
                "Location": t.location or "",
                "Tier": t.tier or "",
                "Players": ", ".join(p.display() for p in t.attendees),
                "# Players": str(len(t.attendees)),
                "Source": t.source,
                "URL": t.event_url,
            }
        )
    return rows
