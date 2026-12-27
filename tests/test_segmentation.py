from app.main import paragraph_ranges


def test_single_paragraph_covers_entire_script():
    text = "A short documentary narration."
    assert paragraph_ranges(text) == [(0, len(text))]


def test_multiple_paragraphs_preserve_all_characters():
    text = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
    ranges = paragraph_ranges(text)
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(text)
    assert "".join(text[start:end] for start, end in ranges) == text
    assert all(ranges[i][1] == ranges[i + 1][0] for i in range(len(ranges) - 1))


def test_devanagari_and_roman_hinglish_are_preserved():
    text = "Yeh pehla scene hai.\n\nयह दूसरा दृश्य है।"
    ranges = paragraph_ranges(text)
    assert "".join(text[start:end] for start, end in ranges) == text


def test_blank_lines_and_trailing_whitespace_are_not_lost():
    text = "\n\nOpening line.\n\nClosing line.\n  "
    ranges = paragraph_ranges(text)
    assert ranges == [(0, len(text))]
    assert "".join(text[start:end] for start, end in ranges) == text
