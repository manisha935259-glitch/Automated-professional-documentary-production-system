import hashlib


def test_sha256_is_stable_for_exact_utf8_text():
    text = "Hubble telescope — यह एक test है।\nSecond line."
    first = hashlib.sha256(text.encode("utf-8")).hexdigest()
    second = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert first == second


def test_unicode_and_line_breaks_are_not_normalised():
    text = "Line one.\r\nLine two.  "
    encoded = text.encode("utf-8")
    restored = encoded.decode("utf-8")
    assert restored == text
