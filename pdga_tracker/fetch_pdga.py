"""PDGA source: fetch and parse a player's upcoming events.

Robustness strategy
-------------------
PDGA is a Drupal site and does not document its markup. The section label
"Upcoming Events" is not necessarily an <h1>-<h6> heading — it may be a styled
<div>/<span>. Event dates are written date-first, e.g.:

    "Sat, Aug 22, 2026: Cedar Creek Open"

So the parser does NOT assume heading tags or CSS classes:

  1. Locate the "Upcoming Events" label by its TEXT, in any element.
  2. Walk forward from there collecting links to event pages, stopping at the
     next section label (a text node mentioning results / career / statistics…).
  3. If that finds nothing (unexpected layout), fall back to scanning the whole
     page for event links and keeping only those with a parseable date — past
     events are then dropped downstream by the aggregator, leaving the upcoming
     ones.

Every fetch also records a `debug` dict so the UI can explain a zero result
(HTTP status, whether the label was found, how many event links were seen).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Comment, NavigableString

from .fetch_base import Fetcher
from .models import Player, PlayerResult, Tournament
from .normalize import clean_text, parse_date_range

PDGA_BASE = "https://www.pdga.com"
PLAYER_URL = PDGA_BASE + "/player/{number}"

# A realistic browser User-Agent. PDGA / any bot protection is far less likely
# to serve a challenge page to this than to a custom scraper UA — which was a
# plausible cause of empty results from a cloud server IP.
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_EVENT_HREF_RE = re.compile(r"/event/|/tour/event/")
# Text of a *following* section label that marks the end of the upcoming list.
_STOP_RE = re.compile(
    r"\b(results?|career|statistics|current year|player of the year|awards?|"
    r"ratings? detail|past events?|recent events?)\b",
    re.I,
)
_BLOCK_MARKERS = (
    "just a moment",
    "cf-browser-verification",
    "attention required",
    "access denied",
    "enable javascript and cookies",
    "verifying you are human",
)


def _extract_name(soup: BeautifulSoup, number: int) -> str:
    """Full name from the <h1> (e.g. 'Paul McBeth #27523' -> 'Paul McBeth')."""
    h1 = soup.find("h1")
    if not h1:
        return ""
    txt = clean_text(h1.get_text(" ", strip=True))
    name = re.sub(r"#\s*\d+.*$", "", txt).strip()
    return name or txt


def _record_from_link(a, base_url: str) -> Optional[Dict[str, str]]:
    href = a.get("href") or ""
    if not _EVENT_HREF_RE.search(href):
        return None
    url = urljoin(base_url, href).rstrip("/")
    name = clean_text(a.get_text(" ", strip=True))
    if not name:
        return None
    row = a.find_parent(["li", "tr"]) or a.parent
    row_text = clean_text(row.get_text(" ", strip=True)) if row else name
    # Remove the event name; whatever remains is the date text (order-agnostic,
    # so "Aug 22, 2026: Name" and "Name Aug 22, 2026" both work).
    date_text = row_text.replace(name, "", 1).strip(" -–—|·,:")
    return {"name": name, "url": url, "date_text": date_text}


def _find_label(soup: BeautifulSoup) -> Optional[object]:
    """Element whose text is the 'Upcoming Events' label, in ANY tag."""
    for node in soup.find_all(string=re.compile(r"upcoming\s+event", re.I)):
        # HTML comments are strings too — ignore them.
        if isinstance(node, Comment):
            continue
        text = node.strip()
        # A short label, not a paragraph that merely mentions the phrase.
        if len(text) > 60:
            continue
        parent = node.parent
        # Skip a nav/menu link that merely says "Upcoming Events".
        if parent and parent.name == "a":
            continue
        return parent
    return None


def _extract_region(label) -> List[Dict[str, str]]:
    """Collect event links after the label, up to the next section label."""
    records: List[Dict[str, str]] = []
    seen: set[str] = set()
    base = ""  # resolved by caller; region records use absolute later
    for el in label.next_elements:
        if isinstance(el, Comment):
            continue
        if isinstance(el, NavigableString):
            text = el.strip()
            if text and _STOP_RE.search(text):
                break
            continue
        if getattr(el, "name", None) == "a":
            rec = _record_from_link(el, base)
            if rec and rec["url"] not in seen:
                seen.add(rec["url"])
                records.append(rec)
    return records


def _extract_all(soup: BeautifulSoup) -> List[Dict[str, str]]:
    """Fallback: every event link on the page (dedup by url)."""
    records: List[Dict[str, str]] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=_EVENT_HREF_RE):
        rec = _record_from_link(a, "")
        if rec and rec["url"] not in seen:
            seen.add(rec["url"])
            records.append(rec)
    return records


def parse_player_page(html: str, number: int, base_url: str = "") -> PlayerResult:
    """Pure function: HTML -> PlayerResult. No network; unit-testable."""
    base_url = base_url or PLAYER_URL.format(number=number)
    soup = BeautifulSoup(html, "html.parser")
    player = Player(number=number, name=_extract_name(soup, number))

    label = _find_label(soup)
    region = _extract_region(label) if label is not None else []
    fallback_used = False
    records = region
    if not records:
        fallback_used = True
        records = _extract_all(soup)

    tournaments: List[Tournament] = []
    for raw in records:
        url = urljoin(base_url, raw["url"]).rstrip("/") if raw["url"] else raw["url"]
        # region records were built with empty base; resolve here.
        if not url.startswith("http"):
            url = urljoin(base_url, raw["url"]).rstrip("/")
        start, end = parse_date_range(raw["date_text"])
        # In fallback mode, drop links we couldn't date at all — those are nav /
        # misc links, not real events. (The aggregator drops past-dated ones.)
        if fallback_used and start is None:
            continue
        tournaments.append(
            Tournament(
                name=raw["name"],
                start_date=start,
                end_date=end,
                location="",
                tier=None,
                source="PDGA",
                event_url=url,
                attendees=[player],
                raw_date_text=raw["date_text"],
            )
        )

    debug = {
        "html_len": len(html),
        "name_found": bool(player.name),
        "label_found": label is not None,
        "region_events": len(region),
        "fallback_used": fallback_used,
        "event_links_on_page": len(_extract_all(soup)) if fallback_used else None,
        "parsed_events": len(tournaments),
    }
    return PlayerResult(player=player, tournaments=tournaments, ok=True, debug=debug)


def _looks_blocked(html: str) -> bool:
    head = html[:4000].lower()
    return any(marker in head for marker in _BLOCK_MARKERS)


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
            Player(number),
            ok=False,
            error=f"HTTP {resp.status_code}",
            debug={"http_status": resp.status_code},
        )
    if _looks_blocked(resp.text):
        return PlayerResult(
            Player(number),
            ok=False,
            error="blocked by bot protection (challenge page returned)",
            debug={"http_status": 200, "html_len": len(resp.text), "blocked": True},
        )

    result = parse_player_page(resp.text, number, base_url=url)
    result.debug["http_status"] = resp.status_code
    return result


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
