"""Common fetcher interface.

v1 ships only PDGAFetcher. The Disc Golf Scene fetcher (v2) will implement this
same interface so the aggregation and GUI layers never learn how many sources
exist — they just consume PlayerResult objects.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from .models import PlayerResult


class Fetcher(ABC):
    """Turns a list of PDGA numbers into per-player results."""

    #: Human-readable source label, also written onto each Tournament.source.
    source_name: str = "base"

    @abstractmethod
    def fetch(self, player_numbers: List[int]) -> List[PlayerResult]:
        """Fetch upcoming events for each player number."""
        raise NotImplementedError
