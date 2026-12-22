"""Review shows the sentence around a quote, without changing the document text."""
from extraction.source_text import sentence_around


def test_the_sentence_that_holds_the_quote_is_returned():
    text = "Contract nr. 112 din 2026. Salariul brut este de 7.850 lei pe\nlună. Plata se face lunar."
    assert sentence_around(text, "7.850 lei") == ("Salariul brut este de ", "7.850 lei", " pe lună.")


def test_short_abbreviations_do_not_end_a_sentence():
    assert sentence_around("Contract nr. 112 din iulie.", "112")[0] == "Contract nr. "


def test_long_text_is_shortened_and_a_missing_quote_is_none():
    before, quote, after = sentence_around("a " * 400 + "TARGET" + " b" * 400, "TARGET")
    assert quote == "TARGET" and before.startswith("…") and after.endswith("…")
    assert len(before) <= 301 and len(after) <= 301
    assert sentence_around("Some text", "absent") is None and sentence_around("Some text", "") is None
