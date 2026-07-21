"""Core data models for the tracker.

These are deliberately source-agnostic. v1 only populates them from PDGA, but
the same shapes are what a future Disc Golf Scene fetcher will emit, so nothing
downstream (aggregation, GUI) needs to change when that source is added.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional


@dataclass(frozen=True)
class Player:
    """A tracked player, identified by PDGA number and (best-effort) full name."""

    number: int
    name: str = ""

    def display(self) -> str:
        """Render as 'Full Name (#12345)', falling back to just the number."""
        name = self.name.strip()
        return f"{name} (#{self.number})" if name else f"#{self.number}"


@dataclass
class Tournament:
    """A single upcoming event. `attendees` are the tracked players attending it."""

    name: str
    start_date: Optional[date]
    end_date: Optional[date]
    location: str = ""
    tier: Optional[str] = None
    source: str = "PDGA"
    event_url: str = ""
    attendees: List[Player] = field(default_factory=list)
    # Original date string kept verbatim so unparseable dates are debuggable
    # rather than silently dropped.
    raw_date_text: str = ""

    def dedup_key(self) -> str:
        """Key used to merge the same event seen across multiple players.

        The canonical event URL is the reliable identifier; fall back to
        (name, start_date) when a URL is somehow missing.
        """
        if self.event_url:
            return self.event_url.rstrip("/")
        return f"{self.name.strip().lower()}|{self.start_date}"


@dataclass
class PlayerResult:
    """Outcome of fetching one player's page — success or a captured error."""

    player: Player
    tournaments: List[Tournament] = field(default_factory=list)
    ok: bool = True
    error: Optional[str] = None
    # Free-form diagnostics (http status, whether the section was found, link
    # counts, etc.) surfaced in the UI when a fetch returns nothing useful.
    debug: dict = field(default_factory=dict)
