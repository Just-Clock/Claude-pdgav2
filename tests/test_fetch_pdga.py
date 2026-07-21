from datetime import date
from pathlib import Path

import pytest

from pdga_tracker.fetch_pdga import parse_player_page

FIXTURE = Path(__file__).parent / "fixtures" / "player_27523.html"


@pytest.fixture(scope="module")
def result():
    html = FIXTURE.read_text(encoding="utf-8")
    return parse_player_page(html, number=27523)


def test_extracts_full_name(result):
    assert result.ok
    assert result.player.name == "Paul McBeth"
    assert result.player.number == 27523


def test_player_display_format(result):
    assert result.player.display() == "Paul McBeth (#27523)"


def test_finds_all_upcoming_events(result):
    assert len(result.tournaments) == 5


def test_event_names_and_absolute_urls(result):
    first = result.tournaments[0]
    assert first.name == "DGPT+ Ledgestone Open"
    assert first.event_url == "https://www.pdga.com/tour/event/96414"
    assert first.start_date == date(2026, 7, 30)
    assert first.source == "PDGA"
    # Relative hrefs get resolved against the player URL.
    assert result.tournaments[1].event_url == "https://www.pdga.com/tour/event/96415"


def test_dash_in_event_name_does_not_break_date(result):
    # "DGPT - Discmania Challenge" contains a hyphen; the date must still parse.
    ev = result.tournaments[1]
    assert ev.name == "DGPT - Discmania Challenge"
    assert ev.start_date == date(2026, 8, 7)


def test_ignores_nav_and_past_results(result):
    urls = {t.event_url for t in result.tournaments}
    assert "https://www.pdga.com/tour/event/00000" not in urls  # nav decoy
    assert "https://www.pdga.com/tour/event/95000" not in urls  # past-results decoy


def test_attendee_is_the_player(result):
    for t in result.tournaments:
        assert result.player in t.attendees


def test_all_events_have_a_dedup_key(result):
    keys = {t.dedup_key() for t in result.tournaments}
    assert len(keys) == 5  # all distinct
