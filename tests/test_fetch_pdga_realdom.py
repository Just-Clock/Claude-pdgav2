"""Tests for the real-world PDGA structure: non-heading label, date-first rows,
and the whole-page fallback path."""

from datetime import date
from pathlib import Path

import pytest

from pdga_tracker.fetch_pdga import parse_player_page

FIXTURE = Path(__file__).parent / "fixtures" / "player_168353.html"


@pytest.fixture(scope="module")
def result():
    return parse_player_page(FIXTURE.read_text(encoding="utf-8"), number=168353)


def test_label_found_even_though_not_a_heading(result):
    assert result.debug["label_found"] is True
    assert result.debug["fallback_used"] is False
    assert result.player.name == "Some Player"


def test_extracts_three_upcoming_events(result):
    assert len(result.tournaments) == 3
    names = [t.name for t in result.tournaments]
    assert names == [
        "Cedar Creek Open",
        "King of the North",
        "21st Annual Lake Superior Open",
    ]


def test_dates_parsed_from_date_first_rows(result):
    assert result.tournaments[0].start_date == date(2026, 8, 22)
    assert result.tournaments[1].start_date == date(2026, 9, 12)
    assert result.tournaments[2].start_date == date(2026, 10, 2)


def test_absolute_urls_and_source(result):
    assert result.tournaments[0].event_url == "https://www.pdga.com/tour/event/70001"
    assert all(t.source == "PDGA" for t in result.tournaments)


def test_recent_results_and_nav_excluded(result):
    urls = {t.event_url for t in result.tournaments}
    assert "https://www.pdga.com/tour/event/69000" not in urls  # past result
    assert "https://www.pdga.com/tour/event/00001" not in urls  # nav link


# --------------------------------------------------------------------------- #
# Fallback path: no recognizable "Upcoming Events" label at all
# --------------------------------------------------------------------------- #
FALLBACK_HTML = """
<html><body>
  <h1>Fallback Player #9999</h1>
  <div>No section labels here at all.</div>
  <p><a href="/tour/event/5001">Future Event</a> Sat, Aug 22, 2026</p>
  <p><a href="/tour/event/5002">Undated Junk Link</a> some words</p>
</body></html>
"""


def test_fallback_keeps_dated_events_and_drops_undated():
    res = parse_player_page(FALLBACK_HTML, number=9999)
    assert res.debug["fallback_used"] is True
    urls = {t.event_url for t in res.tournaments}
    assert "https://www.pdga.com/tour/event/5001" in urls   # dated -> kept
    assert "https://www.pdga.com/tour/event/5002" not in urls  # undated -> dropped
    assert len(res.tournaments) == 1
