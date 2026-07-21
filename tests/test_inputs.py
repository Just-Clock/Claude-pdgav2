from pdga_tracker.inputs import parse_player_numbers


def test_newline_separated():
    assert parse_player_numbers("27523\n75892\n51739") == [27523, 75892, 51739]


def test_mixed_separators():
    assert parse_player_numbers("27523, 75892  51739;12345") == [
        27523,
        75892,
        51739,
        12345,
    ]


def test_dedup_preserves_order():
    assert parse_player_numbers("27523\n75892\n27523") == [27523, 75892]


def test_strips_comment_lines_and_inline_comments():
    text = "# my players\n27523  # McBeth\n75892\n"
    assert parse_player_numbers(text) == [27523, 75892]


def test_empty_and_none():
    assert parse_player_numbers("") == []
    assert parse_player_numbers(None) == []
