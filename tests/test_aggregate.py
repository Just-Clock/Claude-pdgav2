from datetime import date

from pdga_tracker.aggregate import (
    aggregate,
    build_table,
    collect_errors,
    format_date_range,
    merge_tournaments,
    sort_tournaments,
)
from pdga_tracker.models import Player, PlayerResult, Tournament

TODAY = date(2026, 7, 21)

MCBEATH = Player(27523, "Paul McBeth")
GANNON = Player(75892, "Gannon Buhr")
KRISTIN = Player(51739, "Kristin Tattar")


def _t(name, url, start, end=None, attendees=None, location="", tier=None):
    return Tournament(
        name=name,
        start_date=start,
        end_date=end,
        location=location,
        tier=tier,
        source="PDGA",
        event_url=url,
        attendees=list(attendees or []),
    )


def _result(player, tournaments, ok=True, error=None):
    return PlayerResult(player=player, tournaments=tournaments, ok=ok, error=error)


# --------------------------------------------------------------------------- #
# Dedup + attendee merge
# --------------------------------------------------------------------------- #
def test_same_event_across_players_becomes_one_row_with_merged_attendees():
    url = "https://www.pdga.com/tour/event/97344"
    r1 = _result(MCBEATH, [_t("Worlds", url, date(2026, 8, 26), date(2026, 8, 30), [MCBEATH])])
    r2 = _result(GANNON, [_t("Worlds", url, date(2026, 8, 26), date(2026, 8, 30), [GANNON])])

    out = aggregate([r1, r2], today=TODAY)

    assert len(out) == 1
    assert len(out[0].attendees) == 2
    assert [p.number for p in out[0].attendees] == [27523, 75892]  # sorted by number


def test_attendee_merge_prefers_known_name():
    url = "https://www.pdga.com/tour/event/1"
    named = _t("E", url, date(2026, 9, 1), attendees=[Player(999, "Real Name")])
    unnamed = _t("E", url, date(2026, 9, 1), attendees=[Player(999, "")])
    merged = merge_tournaments([unnamed, named])
    assert len(merged) == 1
    assert merged[0].attendees[0].name == "Real Name"


def test_different_events_stay_separate():
    r = _result(
        MCBEATH,
        [
            _t("A", "https://www.pdga.com/tour/event/1", date(2026, 8, 1), attendees=[MCBEATH]),
            _t("B", "https://www.pdga.com/tour/event/2", date(2026, 8, 2), attendees=[MCBEATH]),
        ],
    )
    assert len(aggregate([r], today=TODAY)) == 2


# --------------------------------------------------------------------------- #
# Sorting + filtering
# --------------------------------------------------------------------------- #
def test_sorted_soonest_first():
    r = _result(
        MCBEATH,
        [
            _t("Later", "u/3", date(2026, 9, 4), attendees=[MCBEATH]),
            _t("Sooner", "u/1", date(2026, 7, 30), attendees=[MCBEATH]),
            _t("Middle", "u/2", date(2026, 8, 14), attendees=[MCBEATH]),
        ],
    )
    names = [t.name for t in aggregate([r], today=TODAY)]
    assert names == ["Sooner", "Middle", "Later"]


def test_finished_events_dropped_but_ongoing_kept():
    r = _result(
        MCBEATH,
        [
            _t("Past", "u/1", date(2026, 7, 1), date(2026, 7, 5), [MCBEATH]),   # ended
            _t("Ongoing", "u/2", date(2026, 7, 19), date(2026, 7, 23), [MCBEATH]),  # spans today
            _t("Future", "u/3", date(2026, 8, 1), attendees=[MCBEATH]),
        ],
    )
    names = [t.name for t in aggregate([r], today=TODAY)]
    assert names == ["Ongoing", "Future"]


def test_event_starting_today_is_kept():
    r = _result(MCBEATH, [_t("Today", "u/1", TODAY, attendees=[MCBEATH])])
    assert len(aggregate([r], today=TODAY)) == 1


def test_undated_event_sorts_last_and_is_not_dropped():
    r = _result(
        MCBEATH,
        [
            _t("Dated", "u/1", date(2026, 8, 1), attendees=[MCBEATH]),
            _t("Undated", "u/2", None, attendees=[MCBEATH]),
        ],
    )
    out = sort_tournaments(aggregate([r], today=TODAY))
    assert [t.name for t in out] == ["Dated", "Undated"]


def test_failed_player_results_are_ignored_but_collectable():
    good = _result(MCBEATH, [_t("A", "u/1", date(2026, 8, 1), attendees=[MCBEATH])])
    bad = _result(Player(11111), [], ok=False, error="player not found")
    out = aggregate([good, bad], today=TODAY)
    assert len(out) == 1
    errs = collect_errors([good, bad])
    assert len(errs) == 1 and errs[0].error == "player not found"


# --------------------------------------------------------------------------- #
# Formatting + table
# --------------------------------------------------------------------------- #
def test_format_date_range_variants():
    assert format_date_range(date(2026, 8, 7), None) == "Aug 7, 2026"
    assert format_date_range(date(2026, 8, 26), date(2026, 8, 30)) == "Aug 26–30, 2026"
    assert format_date_range(date(2026, 7, 30), date(2026, 8, 2)) == "Jul 30 – Aug 2, 2026"
    assert (
        format_date_range(date(2026, 12, 30), date(2027, 1, 2))
        == "Dec 30, 2026 – Jan 2, 2027"
    )
    assert format_date_range(None, None) == "Date TBD"


def test_build_table_shape_and_player_column():
    url = "https://www.pdga.com/tour/event/97344"
    r1 = _result(MCBEATH, [_t("Worlds", url, date(2026, 8, 26), date(2026, 8, 30), [MCBEATH])])
    r2 = _result(KRISTIN, [_t("Worlds", url, date(2026, 8, 26), date(2026, 8, 30), [KRISTIN])])
    rows = build_table(aggregate([r1, r2], today=TODAY), today=TODAY)
    assert len(rows) == 1
    row = rows[0]
    assert row["Tournament"] == "Worlds"
    assert row["Date"] == "Aug 26–30, 2026"
    assert row["# Players"] == "2"
    # Players rendered as "Name (#num)", sorted by number (Kristin 51739 < McBeth? no)
    assert "Kristin Tattar (#51739)" in row["Players"]
    assert "Paul McBeth (#27523)" in row["Players"]
    assert row["When"] == "in 36 days"


def test_countdown_labels():
    r = _result(
        MCBEATH,
        [
            _t("Today", "u/1", TODAY, attendees=[MCBEATH]),
            _t("Tomorrow", "u/2", date(2026, 7, 22), attendees=[MCBEATH]),
        ],
    )
    rows = build_table(aggregate([r], today=TODAY), today=TODAY)
    labels = {row["Tournament"]: row["When"] for row in rows}
    assert labels["Today"] == "today"
    assert labels["Tomorrow"] == "tomorrow"
