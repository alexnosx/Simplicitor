"""Readable source context for review; no Qt."""
import re

_SENTENCE_END = re.compile(r"(?:(?<=[^\W\d_]{4}[.!?])|(?<=\d[.!?]))\s+(?=[^\W\d_])")


def sentence_around(text: str, quote: str, limit: int = 300) -> tuple[str, str, str] | None:
    """(before, quote, after) for the sentence that holds the quote; None when it is absent."""
    text, quote = " ".join(text.split()), " ".join(quote.split())
    at = text.find(quote) if quote else -1
    if at < 0:
        return None
    end = at + len(quote)
    start = max((m.end() for m in _SENTENCE_END.finditer(text) if m.end() <= at), default=0)
    stop = next((m.start() for m in _SENTENCE_END.finditer(text) if m.start() >= end), len(text))
    before, after = text[start:at], text[end:stop]
    if len(before) > limit:
        before = "…" + before[-limit:]
    if len(after) > limit:
        after = after[:limit] + "…"
    return before, quote, after
