from app.main import paragraph_ranges


def assert_complete_partition(text: str) -> list[tuple[int, int]]:
    ranges = paragraph_ranges(text)
    assert ranges
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(text)
    assert all(ranges[i][1] == ranges[i + 1][0] for i in range(len(ranges) - 1))
    assert "".join(text[start:end] for start, end in ranges) == text
    return ranges


def test_single_paragraph_covers_entire_script():
    text = "A short documentary narration."
    assert assert_complete_partition(text) == [(0, len(text))]


def test_multiple_paragraphs_create_multiple_scenes_and_preserve_source():
    text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
    ranges = assert_complete_partition(text)
    assert len(ranges) == 3


def test_devanagari_and_roman_hinglish_are_preserved():
    text = "Yeh pehla scene hai.\n\nयह दूसरा दृश्य है।"
    ranges = assert_complete_partition(text)
    assert len(ranges) == 2


def test_leading_blank_lines_and_trailing_whitespace_are_preserved():
    text = "\n\nOpening line.\n\nClosing line.\n  "
    ranges = assert_complete_partition(text)
    assert len(ranges) == 2


def test_windows_line_endings_are_supported():
    text = "First paragraph.\r\n\r\nSecond paragraph."
    assert len(assert_complete_partition(text)) == 2


def test_whitespace_only_input_is_partitioned_without_loss():
    text = "  \n\n  "
    assert assert_complete_partition(text) == [(0, len(text))]
