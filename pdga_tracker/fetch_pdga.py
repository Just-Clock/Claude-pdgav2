"""PDGA source: fetch and parse a player's 'Upcoming Events'.

Design note on robustness
--------------------------
The parser does NOT depend on PDGA's CSS class names, which are undocumented and
can change without notice. Instead it:

  1. reads the player's full name from the page <h1>, and
  2. locates the "Upcoming Events" heading by its visible text, then collects
     event links (hrefs containing "/event/") that appear after it and before
     the next section heading.

That keeps navigation links (before the heading) and past-results tables (after
the next heading) out of the result set, and tolerates the section being marked
up as either a list or a table.

The exact live DOM could not be frozen as a fixture inside this build sandbox
(outbound scraping is restricted here), so the bundled fixture reproduces the
verified real content and page shape. The selectors above are intentionally
structure-tolerant; `fetch_player` should still be sanity-checked against a live
PDGA page on first real run.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .fetch_base import Fetcher
from .models import Player, PlayerResult, Tournament
from .normalize import clean_text, parse_date_range

PDGA_BASE = "https://www.pdga.com"
PLAYER_URL = PDGA_BASE + "/player/{number}"
DEFAULT_HEADERS = {
    # Descriptive, honest User-Agent so PDGA can identify the traffic.
    "User-Agent": (
        "PDGA-Tournament-Tracker/1.0 (personal schedule aggregator; "
        "contact via app operator)"
    )
}
_HEADING_RE = re.compile(r"^h[1-6]$")
_EVENT_HREF_RE = re.compile(r"/event/")


def _extract_name(soup: BeautifulSoup, number: int) -> str:
    """Full name from the <h1> (e.g. 'Paul McBeth #27523' -> 'Paul McBeth')."""
    h1 = soup.find("h1")
    if not h1:
        return ""
    txt = clean_text(h1.get_text(" ", strip=True))
    # Drop a trailing '#<number>' and anything after it.
    name = re.sub(r"#\s*\d+.*$", "", txt).strip()
    return name or txt


def _extract_upcoming(soup: BeautifulSoup, base_url: str) -> List[Dict[str, str]]:
    """Return [{name, url, date_text, location}] for each upcoming event."""
    heading = None
    for h in soup.find_all(_HEADING_RE):
        if "upcoming event" in h.get_text(" ", strip=True).lower():
            heading = h
            break
    if heading is None:
        return []

    events: List[Dict[str, str]] = []
    seen: set[str] = set()

    for el in heading.next_elements:
        name = getattr(el, "name", None)
        if name and _HEADING_RE.match(name) and el is not heading:
            break  # reached the next section — stop
        if name != "a":
            continue
        href = el.get("href") or ""
        if not _EVENT_HREF_RE.search(href):
            continue

        url = urljoin(base_url, href).rstrip("/")
        if url in seen:
            continue
        seen.add(url)

        event_name = clean_text(el.get_text(" ", strip=True))
        row = el.find_parent(["li", "tr"]) or el.parent
        row_text = clean_text(row.get_text(" ", strip=True)) if row else event_name
        # Whatever remains after removing the event name is the date (+ maybe
        # location). Kept as a single string; normalize.parse_date_range copes.
        remainder = row_text.replace(event_name, "", 1).strip(" -–—|·,")

        events.append(
            {
                "name": event_name,
                "url": url,
                "date_text": remainder,
                "location": "",  # not reliably present in this section; see notes
            }
        )
    return events


def parse_player_page(html: str, number: int, base_url: str = "") -> PlayerResult:
    """Pure function: HTML -> PlayerResult. No network; unit-testable."""
    base_url = base_url or PLAYER_URL.format(number=number)
    soup = BeautifulSoup(html, "html.parser")
    player = Player(number=number, name=_extract_name(soup, number))

    tournaments: List[Tournament] = []
    for raw in _extract_upcoming(soup, base_url):
        start, end = parse_date_range(raw["date_text"])
        tournaments.append(
            Tournament(
                name=raw["name"],
                start_date=start,
                end_date=end,
                location=raw.get("location", ""),
                tier=None,
                source="PDGA",
                event_url=raw["url"],
                attendees=[player],
                raw_date_text=raw["date_text"],
            )
        )
    return PlayerResult(player=player, tournaments=tournaments, ok=True)


def fetch_player(
    number: int,
    session: Optional[requests.Session] = None,
    timeout: float = 15.0,
) -> PlayerResult:
    """Fetch one player's page live and parse it. Errors are captured, not raised."""
    url = PLAYER_URL.format(number=number)
    http = session or requests
    try:
        resp = http.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    except requests.RequestException as exc:
        return PlayerResult(Player(number), ok=False, error=f"network error: {exc}")

    if resp.status_code == 404:
        return PlayerResult(Player(number), ok=False, error="player not found")
    if resp.status_code != 200:
        return PlayerResult(
            Player(number), ok=False, error=f"HTTP {resp.status_code}"
        )
    return parse_player_page(resp.text, number, base_url=url)


class PDGAFetcher(Fetcher):
    """Fetcher over PDGA profiles, with a polite delay between requests."""

    source_name = "PDGA"

    def __init__(self, delay_seconds: float = 1.0):
        self.delay_seconds = delay_seconds

    def fetch(self, player_numbers: List[int]) -> List[PlayerResult]:
        import time

        session = requests.Session()
        results: List[PlayerResult] = []
        for i, number in enumerate(player_numbers):
            results.append(fetch_player(number, session=session))
            if self.delay_seconds and i < len(player_numbers) - 1:
                time.sleep(self.delay_seconds)
        return results
