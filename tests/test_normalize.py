from datetime import date

import pytest

from pdga_tracker.normalize import parse_date_range


@pytest.mark.parametrize(
    "text, expected",
    [
        # Single day (the shape PDGA uses in the upcoming-events list)
        ("Thu, Jul 30, 2026", (date(2026, 7, 30), None)),
        ("Wed, Aug 26, 2026", (date(2026, 8, 26), None)),
        ("August 2, 2026", (date(2026, 8, 2), None)),
        # Same-month range (year and month only stated once)
        ("August 26-30, 2026", (date(2026, 8, 26), date(2026, 8, 30))),
        # Cross-month range
        ("July 30 - August 2, 2026", (date(2026, 7, 30), date(2026, 8, 2))),
        # En-dash variant
        ("July 30 – August 2, 2026", (date(2026, 7, 30), date(2026, 8, 2))),
        # Cross-year range with the year only on the right
        (
            "December 30, 2026 - January 2, 2027",
            (date(2026, 12, 30), date(2027, 1, 2)),
        ),
        # Junk / empty
        ("", (None, None)),
        ("   ", (None, None)),
    ],
)
def test_parse_date_range(text, expected):
    assert parse_date_range(text) == expected


def test_start_never_after_end_for_ranges():
    start, end = parse_date_range("August 26-30, 2026")
    assert start <= end
